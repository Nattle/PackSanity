package dev.nattle.packsanity.runtime

import cnames.structs.PackSanityPythonState
import dev.nattle.packsanity.feature.universaltracker.domain.UniversalTrackerJsonRuntime
import dev.nattle.packsanity.ut.packsanity_python_close
import dev.nattle.packsanity.ut.packsanity_python_create
import dev.nattle.packsanity.ut.packsanity_python_free_string
import dev.nattle.packsanity.ut.packsanity_python_initialize_tracker
import dev.nattle.packsanity.ut.packsanity_python_load_tracker_package
import dev.nattle.packsanity.ut.packsanity_python_load_world
import dev.nattle.packsanity.ut.packsanity_python_update_state
import kotlinx.cinterop.ByteVar
import kotlinx.cinterop.CPointer
import kotlinx.cinterop.CPointerVar
import kotlinx.cinterop.ExperimentalForeignApi
import kotlinx.cinterop.alloc
import kotlinx.cinterop.memScoped
import kotlinx.cinterop.ptr
import kotlinx.cinterop.toKString
import kotlinx.cinterop.value
import platform.Foundation.NSBundle
import platform.darwin.dispatch_queue_create
import platform.darwin.dispatch_sync

/** iOS implementation of the fixed JSON-only CPython boundary on a private UT worker queue. */
@OptIn(ExperimentalForeignApi::class)
class IosUniversalTrackerJsonRuntime(
    pythonHome: String,
    modulePath: String,
) : UniversalTrackerJsonRuntime {
    // A null queue attribute is Apple's serial-queue default.
    private val worker = dispatch_queue_create("dev.nattle.packsanity.universaltracker", null)
    private var state: CPointer<PackSanityPythonState>? = null

    init {
        onWorker {
            state = memScoped {
                val error = alloc<CPointerVar<ByteVar>>()
                packsanity_python_create(pythonHome, modulePath, error.ptr)
                    ?: throw IllegalStateException(
                            error.value?.toKString() ?: "Could not create embedded CPython runtime"
                        )
                        .also { packsanity_python_free_string(error.value) }
            }
        }
    }

    override fun loadTrackerPackage(requestJson: String): String =
        invoke(requestJson, ::packsanity_python_load_tracker_package)

    override fun loadWorld(requestJson: String): String =
        invoke(requestJson, ::packsanity_python_load_world)

    override fun initializeTracker(requestJson: String): String =
        invoke(requestJson, ::packsanity_python_initialize_tracker)

    override fun updateState(stateJson: String): String =
        invoke(stateJson, ::packsanity_python_update_state)

    override fun close() {
        onWorker {
            state?.let(::packsanity_python_close)
            state = null
        }
    }

    private fun invoke(
        requestJson: String,
        call:
            (
                CPointer<PackSanityPythonState>?,
                String,
                CPointer<CPointerVar<ByteVar>>?,
                CPointer<CPointerVar<ByteVar>>?,
            ) -> Int,
    ): String = onWorker {
        memScoped {
            val result = alloc<CPointerVar<ByteVar>>()
            val error = alloc<CPointerVar<ByteVar>>()
            if (call(requireState(), requestJson, result.ptr, error.ptr) == 0) {
                val message = error.value?.toKString() ?: "Embedded CPython call failed"
                packsanity_python_free_string(error.value)
                throw IllegalStateException(message)
            }
            result.value?.toKString().orEmpty().also { packsanity_python_free_string(result.value) }
        }
    }

    private fun requireState(): CPointer<PackSanityPythonState> =
        checkNotNull(state) { "Embedded CPython runtime is closed" }

    private fun <T : Any> onWorker(operation: () -> T): T {
        var result: T? = null
        var failure: Throwable? = null
        dispatch_sync(worker) {
            try {
                result = operation()
            } catch (error: Throwable) {
                failure = error
            }
        }
        failure?.let { throw it }
        return checkNotNull(result) { "Universal Tracker worker completed without a result" }
    }

    companion object {
        /** Uses the UTRuntime resources embedded by the iOS target build phase. */
        fun fromMainBundle(): IosUniversalTrackerJsonRuntime {
            val resources =
                checkNotNull(NSBundle.mainBundle.resourcePath) {
                    "Application bundle resources are unavailable"
                }
            val runtimeRoot = "$resources/UTRuntime"
            return IosUniversalTrackerJsonRuntime(runtimeRoot, "$runtimeRoot/modules")
        }
    }
}
