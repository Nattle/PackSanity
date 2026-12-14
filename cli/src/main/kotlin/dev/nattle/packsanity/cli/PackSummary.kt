package dev.nattle.packsanity.cli

import java.io.File
import java.io.PrintStream
import java.nio.file.Files
import java.nio.file.StandardOpenOption

private val checkDir = System.getenv("PACKSANITY_CHECK_DIR")?.let(::File)

internal class PackIssues {
    private val variantsByMessage = linkedMapOf<String, MutableSet<String>>()

    fun add(uid: String?, message: String) {
        val variants = variantsByMessage.getOrPut(message) { linkedSetOf() }
        if (uid != null) variants.add(uid.ifBlank { "default" })
    }

    fun containsVariant(uid: String) =
        variantsByMessage.values.any { uid.ifBlank { "default" } in it }

    val hasVariantFindings
        get() = variantsByMessage.values.any { it.isNotEmpty() }

    val size
        get() = variantsByMessage.size

    fun lines(compact: Boolean = false): List<String> {
        val lines = mutableListOf<String>()
        val sections = linkedMapOf<String, MutableList<String>>()
        val prefix = "Could not resolve referenced location section: "
        for ((message, variants) in variantsByMessage) {
            val label = if (variants.isEmpty()) "" else "[${variants.joinToString()}] "
            val path = message.removePrefix(prefix)
            if (compact && message.startsWith(prefix) && '/' in path && !path.endsWith('/')) {
                val key = "${label}Unresolved: ${path.substringBeforeLast('/')}/"
                sections.getOrPut(key) { mutableListOf() }.add(path.substringAfterLast('/'))
            } else {
                lines.add(label + message)
            }
        }
        sections.forEach { (parent, names) ->
            lines.add(
                parent + if (names.size == 1) names.single() else names.joinToString(", ", "{", "}")
            )
        }
        return lines
    }
}

internal class PackSummary(private val strict: Boolean = false) {
    val warnings = PackIssues()
    val errors = PackIssues()
    val compatibility = PackIssues()

    // Native log messages are advisory. Only variant validation findings affect strict mode.
    val strictFailure
        get() = strict && warnings.hasVariantFindings

    val failed
        get() = errors.size > 0 || strictFailure

    fun failedVariant(uid: String) =
        errors.containsVariant(uid) || (strict && warnings.containsVariant(uid))

    private fun addNativeMessage(message: String) {
        when {
            message.isBlank() -> return
            // PopTracker installs the new layout. Re-registering a layout is supported.
            message.startsWith("replacing existing layout \"") -> return
            message.startsWith("renaming duplicate location \"") -> compatibility.add(null, message)
            else -> warnings.add(null, message)
        }
    }

    // The shell captures native stderr outside the JVM.
    fun collectNativeMessages() {
        val dir = checkDir ?: return
        var message = ""
        File(dir, "native").forEachLine { line ->
            if (line.isBlank()) return@forEachLine
            if (line.first().isWhitespace() && message.isNotEmpty()) {
                message += " " + line.trim()
            } else {
                addNativeMessage(message)
                message = line.removePrefix("WARNING: ").trim()
            }
        }
        addNativeMessage(message)
    }

    fun printReport() {
        if (failed && checkDir != null) {
            val path = checkDir.resolve("report").toPath()
            PrintStream(Files.newOutputStream(path, StandardOpenOption.CREATE_NEW))
                .use(::writeReport)
        } else writeReport(if (failed) System.err else System.out)
    }

    private fun writeReport(out: PrintStream) {
        out.println()
        out.println("Pack report")
        if (strictFailure) out.println("Strict validation failed on pack warnings.")
        for ((title, issues) in
            listOf(
                "Errors" to errors,
                "Warnings" to warnings,
                "Compatibility notes" to compatibility,
            )) {
            if (issues === compatibility && issues.size == 0) continue
            out.println("$title (${issues.size})")
            if (issues.size == 0) out.println("  None")
            issues.lines(compact = true).forEach { out.println("  - $it") }
        }
    }
}
