package dev.nattle.packsanity.runtime

import android.content.Context
import dev.nattle.packsanity.feature.universaltracker.domain.UniversalTrackerJsonRuntime
import dev.nattle.packsanity.ut.PythonNativeRuntime
import dev.nattle.packsanity.ut.PythonRuntimeAssets

/** Android production bridge. Construct and use from the dedicated UT worker only. */
class AndroidUniversalTrackerJsonRuntime(
    pythonHome: String,
    modulePath: String,
) : UniversalTrackerJsonRuntime {
    private val nativeRuntime = PythonNativeRuntime(pythonHome, modulePath)

    override fun loadTrackerPackage(requestJson: String): String =
        nativeRuntime.loadTrackerPackage(requestJson)

    override fun loadWorld(requestJson: String): String = nativeRuntime.loadWorld(requestJson)

    override fun initializeTracker(requestJson: String): String =
        nativeRuntime.initializeTracker(requestJson)

    override fun updateState(stateJson: String): String = nativeRuntime.updateState(stateJson)

    override fun close() = nativeRuntime.close()

    companion object {
        /** Must be called from the dedicated UT worker, not the UI thread. */
        fun fromAssets(context: Context): AndroidUniversalTrackerJsonRuntime {
            val paths = PythonRuntimeAssets(context).install()
            return AndroidUniversalTrackerJsonRuntime(paths.pythonHome, paths.modulePath)
        }
    }
}
