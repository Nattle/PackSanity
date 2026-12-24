import dev.nattle.packsanity.runtime.IosLuaPackRuntime
import dev.nattle.packsanity.runtime.IosUniversalTrackerJsonRuntime

// Compile both targets against the published Kotlin API without consumer C interop.
fun openAndClose(pythonHome: String, modules: String) {
    val lua = IosLuaPackRuntime()
    try {
        lua.execute("function answer(_) return 42 end", "@consumer")
        check(lua.callInteger("answer", "") == 42)
    } finally {
        lua.close()
    }
    IosUniversalTrackerJsonRuntime(pythonHome, modules).close()
}
