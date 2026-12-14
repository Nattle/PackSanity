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

internal class PackSummary {
    val warnings = PackIssues()
    val errors = PackIssues()
    val failed
        get() = errors.size > 0

    // The shell captures native stderr outside the JVM. These notices have never
    // affected strict mode, unlike the parser and callback diagnostics.
    fun collectNativeMessages() {
        val dir = checkDir ?: return
        var message = ""
        File(dir, "native").forEachLine { line ->
            if (line.isBlank()) return@forEachLine
            if (line.first().isWhitespace() && message.isNotEmpty()) {
                message += " " + line.trim()
            } else {
                if (message.isNotEmpty()) warnings.add(null, message)
                message = line.removePrefix("WARNING: ").trim()
            }
        }
        if (message.isNotEmpty()) warnings.add(null, message)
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
        for ((title, issues) in listOf("Warnings" to warnings, "Errors" to errors)) {
            out.println("$title (${issues.size})")
            if (issues.size == 0) out.println("  None")
            issues.lines(compact = true).forEach { out.println("  - $it") }
        }
    }
}
