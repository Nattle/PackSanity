package dev.nattle.packsanity.runtime

import cnames.structs.PackSanityLuaState
import dev.nattle.packsanity.feature.packruntime.domain.LuaPackRuntime
import dev.nattle.packsanity.lua.packsanity_lua_begin_refresh
import dev.nattle.packsanity.lua.packsanity_lua_call_boolean_bytes
import dev.nattle.packsanity.lua.packsanity_lua_call_integer_bytes
import dev.nattle.packsanity.lua.packsanity_lua_call_string_bytes
import dev.nattle.packsanity.lua.packsanity_lua_close
import dev.nattle.packsanity.lua.packsanity_lua_create
import dev.nattle.packsanity.lua.packsanity_lua_end_refresh
import dev.nattle.packsanity.lua.packsanity_lua_execute
import dev.nattle.packsanity.lua.packsanity_lua_free_string
import dev.nattle.packsanity.lua.packsanity_lua_register_module
import dev.nattle.packsanity.lua.packsanity_lua_register_pack_file
import dev.nattle.packsanity.lua.packsanity_lua_set_provider_count
import kotlinx.cinterop.ByteVar
import kotlinx.cinterop.CPointer
import kotlinx.cinterop.CPointerVar
import kotlinx.cinterop.ExperimentalForeignApi
import kotlinx.cinterop.IntVar
import kotlinx.cinterop.LongVar
import kotlinx.cinterop.ULongVar
import kotlinx.cinterop.addressOf
import kotlinx.cinterop.alloc
import kotlinx.cinterop.cstr
import kotlinx.cinterop.memScoped
import kotlinx.cinterop.ptr
import kotlinx.cinterop.readBytes
import kotlinx.cinterop.toKString
import kotlinx.cinterop.usePinned
import kotlinx.cinterop.value

/** iOS glue for the pinned, sandboxed Lua runtime from the matching native archive. */
@OptIn(ExperimentalForeignApi::class)
class IosLuaPackRuntime(
    memoryLimitBytes: Long = DEFAULT_MEMORY_LIMIT_BYTES,
    instructionLimit: Long = DEFAULT_INSTRUCTION_LIMIT,
) : LuaPackRuntime {
    private var state: CPointer<PackSanityLuaState>? =
        packsanity_lua_create(memoryLimitBytes, instructionLimit)
            ?: error("Could not create Lua runtime")

    private var refreshActive = false

    override fun beginRefresh(instructionLimit: Long) {
        val current = requireState()
        require(instructionLimit > 0) { "Refresh limit must be positive" }
        check(!refreshActive) { "Lua refresh already active" }
        packsanity_lua_begin_refresh(current, instructionLimit)
        refreshActive = true
    }

    override fun endRefresh() {
        val current = requireState()
        check(refreshActive) { "Lua refresh is not active" }
        packsanity_lua_end_refresh(current)
        refreshActive = false
    }

    override fun registerModule(name: String, source: String, chunkName: String) {
        invoke("Could not compile Lua module") { error ->
            packsanity_lua_register_module(requireState(), name, source, chunkName, error.ptr)
        }
    }

    override fun registerPackFile(path: String, contents: ByteArray) {
        contents.usePinned { pinned ->
            invoke("Could not register pack file") { error ->
                packsanity_lua_register_pack_file(
                    requireState(),
                    path,
                    if (contents.isEmpty()) null else pinned.addressOf(0),
                    contents.size.toULong(),
                    error.ptr,
                )
            }
        }
    }

    override fun execute(source: String, chunkName: String) {
        invoke("Could not execute Lua chunk") { error ->
            packsanity_lua_execute(requireState(), source, chunkName, error.ptr)
        }
    }

    override fun setProviderCount(code: String, count: Int) {
        invoke("Provider count callback failed") { error ->
            packsanity_lua_set_provider_count(requireState(), code, count, error.ptr)
        }
    }

    override fun callBoolean(functionName: String, argument: String): Boolean = memScoped {
        val bytes = argument.cstr
        val value = alloc<IntVar>()
        invoke("Lua call failed") { error ->
            packsanity_lua_call_boolean_bytes(
                requireState(),
                functionName.cstr,
                bytes,
                (bytes.size - 1).toULong(),
                value.ptr,
                error.ptr,
            )
        }
        value.value != 0
    }

    override fun callInteger(functionName: String, argument: String): Int = memScoped {
        val bytes = argument.cstr
        val value = alloc<LongVar>()
        invoke("Lua call failed") { error ->
            packsanity_lua_call_integer_bytes(
                requireState(),
                functionName.cstr,
                bytes,
                (bytes.size - 1).toULong(),
                value.ptr,
                error.ptr,
            )
        }
        value.value.toInt()
    }

    override fun callString(functionName: String, argument: String): String = memScoped {
        val bytes = argument.cstr
        val value = alloc<CPointerVar<ByteVar>>()
        val length = alloc<ULongVar>()
        invoke("Lua call failed") { error ->
            packsanity_lua_call_string_bytes(
                requireState(),
                functionName.cstr,
                bytes,
                (bytes.size - 1).toULong(),
                value.ptr,
                length.ptr,
                error.ptr,
            )
        }
        val result = value.value
        try {
            result?.readBytes(length.value.toInt())?.decodeToString().orEmpty()
        } finally {
            packsanity_lua_free_string(result)
        }
    }

    override fun close() {
        state?.let { packsanity_lua_close(it) }
        state = null
    }

    private fun requireState(): CPointer<PackSanityLuaState> =
        checkNotNull(state) { "Lua runtime is closed" }

    private fun invoke(fallback: String, block: (CPointerVar<ByteVar>) -> Int) = memScoped {
        val error = alloc<CPointerVar<ByteVar>>()
        if (block(error) == 0) {
            val message = error.value?.toKString() ?: fallback
            packsanity_lua_free_string(error.value)
            throw IllegalStateException(message)
        }
    }

    private companion object {
        const val DEFAULT_MEMORY_LIMIT_BYTES = 512L * 1024L * 1024L
        const val DEFAULT_INSTRUCTION_LIMIT = 160_000_000L
    }
}
