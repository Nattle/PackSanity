#pragma once
// Adapted from PopTracker 0.36.0 src/luasandbox/luapackio.cpp (GPL-3.0).
// Keep the bytes in Lua's bounded allocator. The userdata pins its source
// string, including its trailing NUL for the upstream numeric reader.
#include <luaglue/lua_include.h>
#include <string_view>
#include <algorithm>
#include <limits>
#include <new>

struct PackFile {
    std::string_view _data;
    size_t _pointer = 0;
    bool _open = true;

    int read(lua_State*, const char*);
    int read_bytes(lua_State*, size_t);
    int read(lua_State*, int);
    int seek(lua_State*, int);

    static PackFile* self(lua_State* L) {
        return static_cast<PackFile*>(luaL_checkudata(L, 1, "PackFile"));
    }

    static int open(lua_State* L) {
        size_t size;
        const char* data = luaL_checklstring(L, 1, &size);
        new (lua_newuserdatauv(L, sizeof(PackFile), 1)) PackFile{{data, size}};
        lua_pushvalue(L, 1);
        lua_setiuservalue(L, -2, 1);
        if (luaL_newmetatable(L, "PackFile")) {
            static const luaL_Reg methods[] = {
                {"read", [](lua_State* L) { return self(L)->read(L, 2); }},
                {"lines", [](lua_State* L) {
                    self(L);
                    lua_pushvalue(L, 1);
                    lua_pushcclosure(L, [](lua_State* L) {
                        auto* file = static_cast<PackFile*>(lua_touserdata(L, lua_upvalueindex(1)));
                        if (!file->_open) return luaL_error(L, "attempt to use a closed file");
                        return file->read(L, nullptr);
                    }, 1);
                    return 1;
                }},
                {"write", [](lua_State* L) {
                    lua_pushnil(L);
                    lua_pushliteral(L, "Write not supported");
                    lua_pushinteger(L, -1);
                    return 3;
                }},
                {"seek", [](lua_State* L) { return self(L)->seek(L, 2); }},
                {"close", [](lua_State* L) {
                    auto file = self(L);
                    if (!file->_open) return 0;
                    file->_open = false;
                    lua_pushboolean(L, true);
                    return 1;
                }},
                {nullptr, nullptr}
            };
            luaL_newlib(L, methods);
            lua_setfield(L, -2, "__index");
            lua_pushboolean(L, false);
            lua_setfield(L, -2, "__metatable");
        }
        lua_setmetatable(L, -2);
        return 1;
    }
};

int PackFile::read(lua_State* L, const char* mode)
{
    if (mode == nullptr || strcmp(mode, "*line") == 0) {
        if (_pointer >= _data.size()) {
            lua_pushnil(L);
        } else {
            auto cr = _data.find('\r', _pointer);
            auto lf = _data.find('\n', _pointer);
            auto end = (cr == _data.npos) ? lf : (lf == _data.npos) ? cr : std::min(cr, lf);
            if (end == _data.npos) end = _data.size();
            const auto start = _pointer;
            _pointer = end;
            if (_pointer < _data.size() && _data[_pointer] == '\n') {
                _pointer++;
            } else if (_pointer < _data.size() && _data[_pointer] == '\r') {
                _pointer++;
                if (_pointer < _data.size() && _data[_pointer] == '\n') {
                    _pointer++;
                }
            }
            lua_pushlstring(L, _data.data()+start, end-start);
        }
    } else if (strcmp(mode, "*all") == 0) {
        size_t off = std::min(_data.size(), _pointer);
        lua_pushlstring(L, _data.data()+off, _data.size()-off);
    } else if (strcmp(mode, "*number") == 0) {
        if (_pointer >= _data.size()) {
            lua_pushnil(L);
        } else {
            const char* s = _data.data() + _pointer;
            char* next = NULL;
            double val = strtod(s, &next);
            if (next && next != s) {
                _pointer = next - _data.data();
                lua_pushnumber(L, val);
            } else {
                lua_pushnil(L);
            }
        }
    } else {
        luaL_error(L, "unsupported read mode: %s", mode);
    }
    return 1;
}

int PackFile::read_bytes(lua_State* L, size_t bytes)
{
    if (_pointer >= _data.size()) {
        lua_pushnil(L);
        return 1;
    }
    if (bytes > _data.size() - _pointer) {
        bytes = _data.size() - _pointer;
    }
    lua_pushlstring(L, _data.data()+_pointer, bytes);
    _pointer += bytes;
    return 1;
}

int PackFile::read(lua_State* L, int n)
{
    if (!_open) {
        luaL_error(L, "attempt to use a closed file");
        return 0;
    }
    int res = 0;
    int top = lua_gettop(L);
    luaL_checkstack(L, top, "too many read formats");
    for (int i=n; i<=top; i++) {
        if (lua_isinteger(L, i)) {
            res += read_bytes(L, std::max<lua_Integer>(0, lua_tointeger(L, i)));
        } else if (lua_isstring(L, i)) {
            res += read(L, lua_tostring(L, i));
        } else {
            luaL_error(L, "bad argument #%d to read", i);
        }
    }
    return res;
}

int PackFile::seek(lua_State* L, int n)
{
    if (!_open) {
        luaL_error(L, "attempt to use a closed file");
        return 0;
    }
    const char* whence = luaL_optstring(L, n, "cur");
    lua_Integer offset = luaL_optinteger(L, n+1, 0);
    if (strcmp(whence, "") == 0 || strcmp(whence, "cur") == 0) {
        _pointer = offset < 0 && size_t(-static_cast<size_t>(offset)) > _pointer ? 0 : _pointer + offset;
    } else if (strcmp(whence, "set") == 0) {
        _pointer = std::max<lua_Integer>(offset, 0);
    } else if (strcmp(whence, "end") == 0) {
        _pointer = std::max<lua_Integer>(offset, -static_cast<lua_Integer>(_data.size())) + _data.size();
    } else {
        luaL_error(L, "bad argument #%d to 'seek' ('cur', 'set' or 'end' expected)", n);
        return 0;
    }
    if (_pointer <= std::numeric_limits<LUA_INTEGER>::max())
        lua_pushinteger(L, (LUA_INTEGER)_pointer);
    else
        lua_pushnumber(L, (LUA_NUMBER)_pointer);
    return 1;
}
