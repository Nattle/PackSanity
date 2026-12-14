package dev.nattle.packsanity.feature.packruntime.data

import dev.nattle.packsanity.feature.packageimport.data.packPathCaseMappings
import dev.nattle.packsanity.feature.packageimport.data.supplementaryPackPathCaseMappings
import dev.nattle.packsanity.feature.packruntime.domain.model.LoadedTrackerPackage
import dev.nattle.packsanity.feature.packruntime.domain.model.TrackerLocation

internal fun LoadedTrackerPackage.toLuaObjectSeed(
    paths: LuaDefinitionPaths,
    variantUid: String,
): String = buildString {
    val itemDefinitions = items.withIndex().groupBy { it.value.sourcePath }
    val repeatedItemIdPrefix = items.repeatedItemIdPrefix()
    val locationDefinitions = locations.groupBy { it.sourcePath }
    val hasSupplementaryPaths =
        paths.layers.any { layer -> layer.availablePaths.any { it.any(Char::isHighSurrogate) } }
    append("PackSanitySetDefinitionCaseKeys({")
    for ((character, key) in packPathCaseMappings) appendCaseKey(character, key)
    if (hasSupplementaryPaths) {
        for ((character, key) in supplementaryPackPathCaseMappings) appendCaseKey(character, key)
    }
    append("})\n")
    append("PackSanitySetDefinitionPaths(").append(variantUid.toLuaSeedLiteral()).append(",{")
    for (layer in paths.layers) {
        append("{{")
        for (path in layer.availablePaths) {
            append('[').append(path.toLuaSeedLiteral()).append("]=true,")
        }
        append("},{")
        for ((key, path) in layer.pathsByLowercase) appendCaseKey(key, path)
        append("}},")
    }
    append('}')
    append(")\n")
    // PopTracker parses the complete document on Add*. Only the correspondence
    // between native registration order and public snapshot IDs belongs here.
    for ((path, source) in paths.definitions.orEmpty()) {
        append("PackSanityDefine(").append(path.toLuaSeedLiteral()).append(',')
        append(source.toLuaSeedLiteral()).append(",{")
        for ((index, item) in itemDefinitions[path].orEmpty()) {
            append('{').append(item.id.toLuaSeedLiteral()).append(',')
            append(repeatedItemIdStem(repeatedItemIdPrefix, index).toLuaSeedLiteral()).append("},")
        }
        append("},{")
        for (location in locationDefinitions[path].orEmpty()) appendSectionIds(location)
        append("})\n")
    }
}

private fun StringBuilder.appendSectionIds(location: TrackerLocation) {
    for (section in location.sections) append(section.fullId.toLuaSeedLiteral()).append(',')
    for (child in location.children) appendSectionIds(child)
}

private fun StringBuilder.appendCaseKey(character: String, key: String) {
    append('[').append(character.toLuaSeedLiteral()).append("]=")
    append(key.toLuaSeedLiteral()).append(',')
}

internal fun String.toLuaSeedLiteral(): String = buildString {
    append('"')
    this@toLuaSeedLiteral.forEach { character ->
        when (character) {
            '\\' -> append("\\\\")
            '"' -> append("\\\"")
            '\n' -> append("\\n")
            '\r' -> append("\\r")
            '\u0000' -> append("\\000")
            else -> append(character)
        }
    }
    append('"')
}
