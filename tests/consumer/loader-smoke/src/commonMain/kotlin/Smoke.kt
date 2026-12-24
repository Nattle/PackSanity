import dev.nattle.packsanity.core.logging.NoOpPopLogger
import dev.nattle.packsanity.feature.packageimport.domain.PackageArchive
import dev.nattle.packsanity.feature.packruntime.data.*
import dev.nattle.packsanity.feature.packruntime.domain.LuaPackRuntime
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonPrimitive

fun parser() = PackSanityPackParser()

// This separate module must compile and run without access to loader internals.
suspend fun checkLoaderApi(runtime: LuaPackRuntime, archive: PackageArchive) {
    val session = LuaPackSession(runtime)
    try {
        runtime.execute(popTrackerHostBootstrap(), "@consumer/host.lua")
        check(decodeHintArgument("610062") == "a\u0000b")
        check("north".toPackMarkerOrientation() != null)
        check(JsonPrimitive(" 4").packMarkerIntValueOrNull() == 4)
        val layouts = listOf(Json.parseToJsonElement(
            """{"tracker_default":{"type":"itemgrid","rows":[["sword"]]}}"""
        ))
        val definitions = layoutDefinitions(layouts)
        check(PopTrackerItemGridParser(definitions).parse(definitions["tracker_default"]) != null)
        check(extractItemLayoutRows(layouts) == listOf(listOf("sword")))
        check(extractItemLayoutGroups(layouts, NoOpPopLogger).flatMap { it.rows.flatten() } == listOf("sword"))
        check(archive.informationalItemCodes(emptyList(), setOf("sword"), null) { false }.isEmpty())
    } finally {
        session.close()
    }
}
