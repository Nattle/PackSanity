#pragma once
// PackSanity supplies normalized definitions and two Lua-owned module tables.
// Resolve the selected variant in memory, with no filesystem or ZIP access.
#include <luaglue/lua_include.h>
#include "version.h"
#include <string_view>

struct Pack {
    int modules = LUA_NOREF;
    int folded = LUA_NOREF;

    bool readModule(lua_State* L, std::string path, std::string& out) const {
        lua_rawgeti(L, LUA_REGISTRYINDEX, modules);
        if (lua_getfield(L, -1, path.c_str()) == LUA_TNIL) {
            lua_pop(L, 1);
            // Upstream probes .LUA then .lua. Prefer both exact spellings
            // before accepting a folded match for the latter.
            if (path.compare(path.size() - 4, 4, ".lua") != 0) {
                lua_pop(L, 1);
                return false;
            }
            for (auto& c : path) if (c >= 'A' && c <= 'Z') c += 'a' - 'A';
            lua_rawgeti(L, LUA_REGISTRYINDEX, folded);
            lua_getfield(L, -1, path.c_str());
            lua_remove(L, -2);
            lua_rawget(L, -2);
        }
        size_t length;
        auto text = lua_tolstring(L, -1, &length);
        if (text) out.assign(text, length);
        lua_pop(L, 2);
        return text != nullptr;
    }

    // The caller resolves archive layers and exposes one immutable file for Add*.
    std::string variant;
    Version target;
    std::string_view selected;
    bool ReadFile(const std::string&, std::string& out) const {
        out.assign(selected);
        return true;
    }
    Version getTargetPopTrackerVersion() const { return target; }
    const std::string& getVariant() const { return variant; }
};
