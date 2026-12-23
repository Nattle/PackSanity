// SPDX-License-Identifier: GPL-3.0-only
// One PopTracker core per bounded Lua state. No UI, filesystem or network client.
#include <core/imagereference.h>
#include <core/tracker.h>
#include <luasandbox/packfile.h>
#include <luasandbox/require.h>

// PopTracker catches errors in hosted item callbacks. Keep them observable
// through the same drain API as ScriptHost and Archipelago failures.
void packsanity_callback_error(lua_State* L) {
    lua_getfield(L, LUA_REGISTRYINDEX, "PackSanity.errors");
    if (lua_istable(L, -1)) {
        const char* message = lua_tostring(L, -2);
        lua_pushstring(L, message ? message : "PopTracker callback failed");
        lua_rawseti(L, -2, lua_rawlen(L, -2) + 1);
    }
    lua_pop(L, 1);
}

// Keep the client counts in Lua's bounded heap. Raw reads cannot invoke pack
// metamethods in the middle of upstream rule evaluation.
static char providerKey;

bool packsanity_provider_count(lua_State* L, const std::string& code, int& count) {
    lua_rawgetp(L, LUA_REGISTRYINDEX, &providerKey);
    lua_pushlstring(L, code.data(), code.size());
    lua_rawget(L, -2);
    if (lua_isnil(L, -1)) {
        lua_pop(L, 1);
        const auto lower = JsonItem::toLower(code);
        lua_pushlstring(L, lower.data(), lower.size());
        lua_rawget(L, -2);
    }
    const bool found = lua_isinteger(L, -1);
    if (found) count = static_cast<int>(lua_tointeger(L, -1));
    lua_pop(L, 2);
    return found;
}

struct PackSanityTracker {
    Pack pack;
    Tracker tracker;
    ImageReference images;
    size_t remaining;
    int itemHandler = LUA_NOREF;
    int sectionHandler = LUA_NOREF;

    PackSanityTracker(lua_State* L, size_t budget) : tracker(&pack, L), remaining(budget) {
        tracker.onStateChanged += {this, [this](void*, const std::string& id) {
            const auto& item = tracker.getItemById(id);
            if (auto* object = dynamic_cast<const LuaType*>(&item)) notify(itemHandler, *object);
        }};
        tracker.onLocationSectionChanged += {this, [this](void*, const LocationSection& section) {
            notify(sectionHandler, section);
        }};
    }

    void notify(int handler, const LuaType& object) {
        if (handler == LUA_NOREF) return;
        auto* L = tracker._L;
        lua_rawgeti(L, LUA_REGISTRYINDEX, handler);
        object.Lua_Push(L);
        if (lua_pcall(L, 1, 0, 0) != LUA_OK) {
            packsanity_callback_error(L);
            lua_pop(L, 1);
        }
    }

    void reserve(size_t bytes) {
        if (bytes > remaining) throw std::length_error("PopTracker object budget exceeded");
        remaining -= bytes;
    }

    int bind(lua_State* L) {
        lua_setfield(L, LUA_REGISTRYINDEX, "PackSanity.errors");
        sectionHandler = luaL_ref(L, LUA_REGISTRYINDEX);
        itemHandler = luaL_ref(L, LUA_REGISTRYINDEX);
        pack.folded = luaL_ref(L, LUA_REGISTRYINDEX);
        pack.modules = luaL_ref(L, LUA_REGISTRYINDEX);
        lua_pushlightuserdata(L, &pack);
        lua_setfield(L, LUA_REGISTRYINDEX, "Pack");
        return 0;
    }

    int configure(lua_State* L) {
        pack.variant = luaL_checkstring(L, 1);
        pack.target = Version(luaL_optstring(L, 2, ""));
        tracker.setAllowDeferredLogicUpdate(lua_toboolean(L, 3) &&
            (!(pack.target > Version{}) || pack.target >= Version{0, 31, 0}));
        return 0;
    }

    // Only the requested archive file is visible to the upstream loader.
    // Return new objects in registration order for the client's stable IDs.
    int load(lua_State* L) {
        const char* kind = luaL_checkstring(L, 1);
        const char* path = luaL_checkstring(L, 2);
        size_t size;
        const char* data = luaL_checklstring(L, 3, &size);
        reserve(512 + 4 * size);
        auto previous = tracker._jsonItems.empty() ? tracker._jsonItems.end()
                                                  : std::prev(tracker._jsonItems.end());
        const auto firstLocation = tracker._locations.size();
        pack.selected = {data, size};
        bool ok = false;
        if (!strcmp(kind, "items")) ok = tracker.AddItems(path);
        else if (!strcmp(kind, "locations")) ok = tracker.AddLocations(path);
        else if (!strcmp(kind, "maps")) ok = tracker.AddMaps(path);
        else if (!strcmp(kind, "classes")) ok = tracker.AddClasses(path);
        else if (!strcmp(kind, "layouts")) ok = tracker.AddLayouts(path);
        pack.selected = {};
        if (!ok) return 0;
        lua_newtable(L);
        int index = 0;
        auto first = previous == tracker._jsonItems.end() ? tracker._jsonItems.begin() : std::next(previous);
        for (auto it = first; it != tracker._jsonItems.end(); ++it) {
            it->Lua_Push(L);
            lua_rawseti(L, -2, ++index);
        }
        for (size_t i = firstLocation; i < tracker._locations.size(); ++i) {
            for (const auto& section : tracker._locations[i].getSections()) {
                section.Lua_Push(L);
                lua_rawseti(L, -2, ++index);
            }
        }
        return 1;
    }

    int rule(lua_State* L) {
        lua_pushinteger(L, Tracker::runLuaFunction(L, luaL_checkstring(L, 1)));
        return 1;
    }

    int providers(lua_State* L) {
        if (!lua_isnil(L, 1)) luaL_checktype(L, 1, LUA_TTABLE);
        lua_pushvalue(L, 1);
        lua_rawsetp(L, LUA_REGISTRYINDEX, &providerKey);
        tracker._hasHostProviders = lua_istable(L, 1);
        tracker._providerCountCache.clear();
        tracker._accessibilityStale = true;
        tracker._visibilityStale = true;
        return 0;
    }

    int custom(lua_State* L) {
        reserve(2048);
        auto* item = tracker.CreateLuaItem();
        item->_L = L;
        item->Lua_Push(L);
        return 1;
    }

    static BaseItem& item(lua_State* L) {
        if (auto* json = JsonItem::luaL_testthis(L, 1)) return *json;
        return *LuaItem::luaL_checkthis(L, 1);
    }

    // ScriptHost filters the tracker's signals by canProvideCode, using
    // getCodesString for wildcard watches.
    int watch(lua_State* L) {
        auto& source = item(L);
        auto* code = luaL_checkstring(L, 2);
        if (!strcmp(code, "*")) lua_pushstring(L, source.getCodesString().c_str());
        else if (source.canProvideCode(code)) lua_pushvalue(L, 2);
        else return 0;
        return 1;
    }

    int clear(lua_State* L) {
        auto* section = LocationSection::luaL_checkthis(L, 1);
        bool primary = lua_toboolean(L, 2);
        if (section->getClearAsGroup()) {
            for (const auto& code : section->getHostedItems()) {
                auto object = tracker.FindObjectForCode(code.c_str());
                auto action = primary ? BaseItem::Action::Primary : BaseItem::Action::Secondary;
                if (object.type == Tracker::Object::RT::JsonItem)
                    tracker.changeItemState(object.jsonItem->getID(), action);
                else if (object.type == Tracker::Object::RT::LuaItem)
                    tracker.changeItemState(object.luaItem->getID(), action);
            }
        }
        if (primary) section->clearItem();
        else section->unclearItem();
        return 0;
    }

    int access(lua_State* L) {
        auto* section = LocationSection::luaL_checkthis(L, 1);
        if (lua_isnoneornil(L, 2)) section->_hostAccessibility.reset();
        else section->_hostAccessibility = static_cast<int>(luaL_checkinteger(L, 2));
        return 0;
    }

    int change(lua_State* L) {
        auto& source = item(L);
        const char* action = luaL_checkstring(L, 2);
        using Action = BaseItem::Action;
        auto click = !strcmp(action, "primary") ? Action::Primary :
                     !strcmp(action, "secondary") ? Action::Secondary : Action::Single;
        lua_pushboolean(L, tracker.changeItemState(source.getID(), click));
        return 1;
    }

    template<int (PackSanityTracker::*method)(lua_State*)>
    static int call(lua_State* L) {
        auto* host = static_cast<PackSanityTracker*>(lua_touserdata(L, lua_upvalueindex(1)));
        try {
            return (host->*method)(L);
        } catch (const std::exception& error) {
            host->pack.selected = {};
            lua_pushstring(L, error.what());
        }
        return lua_error(L);
    }

    void install(lua_State* L) {
        Tracker::Lua_Register(L);
        JsonItem::Lua_Register(L);
        LuaItem::Lua_Register(L);
        Location::Lua_Register(L);
        LocationSection::Lua_Register(L);
        ImageReference::Lua_Register(L);
        tracker.Lua_Push(L);
        lua_setglobal(L, "Tracker");
        images.Lua_Push(L);
        lua_setglobal(L, "ImageReference");
        static const luaL_Reg methods[] = {
            {"bind", call<&PackSanityTracker::bind>}, {"require", luasandbox_require},
            {"file", PackFile::open}, {"configure", call<&PackSanityTracker::configure>},
            {"load", call<&PackSanityTracker::load>}, {"custom", call<&PackSanityTracker::custom>},
            {"watch", call<&PackSanityTracker::watch>}, {"clear", call<&PackSanityTracker::clear>},
            {"rule", call<&PackSanityTracker::rule>},
            {"providers", call<&PackSanityTracker::providers>},
            {"access", call<&PackSanityTracker::access>}, {"change", call<&PackSanityTracker::change>},
            {nullptr, nullptr}
        };
        lua_newtable(L);
        lua_pushlightuserdata(L, this);
        luaL_setfuncs(L, methods, 1);
        lua_setglobal(L, "__packsanity_core");
    }
};

extern "C" void packsanity_install_core(lua_State* L, void** handle, size_t budget) {
    try {
        auto* host = new PackSanityTracker(L, budget);
        *handle = host;
        host->install(L);
        return;
    } catch (...) {}
    luaL_error(L, "Could not initialize PopTracker");
}

extern "C" void packsanity_free_core(void* handle) {
    delete static_cast<PackSanityTracker*>(handle);
}
