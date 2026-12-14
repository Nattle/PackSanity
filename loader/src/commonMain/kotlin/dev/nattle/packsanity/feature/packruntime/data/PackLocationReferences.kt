package dev.nattle.packsanity.feature.packruntime.data

import dev.nattle.packsanity.core.logging.PopLogger
import dev.nattle.packsanity.feature.packruntime.domain.model.TrackerLocation
import dev.nattle.packsanity.feature.packruntime.domain.model.TrackerLocationSection

/** Match Location::FromJSON. A declared parent supplies rules, not a new path. */
internal fun List<TrackerLocation>.applyDeclaredParents(
    diagnostics: MutableList<String>
): List<TrackerLocation> {
    val earlier = linkedMapOf<String, TrackerLocation>()
    return groupBy { it.sourcePath }
        .values
        .flatMap { batch ->
            val registered = batch.map { location ->
                val declared = location.declaredParent?.removePrefix("@").orEmpty()
                if (declared.isEmpty()) return@map location
                val parent =
                    earlier[declared]
                        ?: earlier.entries.firstOrNull { it.key.endsWith(declared) }?.value
                if (parent == null) {
                    diagnostics +=
                        "Could not resolve location parent '$declared' for '${location.name}'"
                    location
                } else location.inheritRulesFrom(parent)
            }
            registered.forEach { earlier.index(it, "") }
            registered
        }
}

// Registration order, including upstream's duplicate suffixes, matters for partial matches.
private fun MutableMap<String, TrackerLocation>.index(location: TrackerLocation, prefix: String) {
    val path = prefix + location.name
    var id = path
    var duplicate = 1
    while (containsKey(id)) id = "$path[${duplicate++}]"
    this[id] = location
    location.children.forEach { index(it, "$path/") }
}

private fun TrackerLocation.inheritRulesFrom(parent: TrackerLocation): TrackerLocation {
    if (parent.accessRules.isEmpty() && parent.visibilityRules.isEmpty()) return this
    // The subtree already carries its nested rules. Apply the registered parent's rules once.
    return copy(
        accessRules = mergeRules(parent.accessRules, accessRules),
        visibilityRules = mergeRules(parent.visibilityRules, visibilityRules),
        sections =
            sections.map { section ->
                section.copy(
                    accessRules = mergeRules(parent.accessRules, section.accessRules),
                    visibilityRules = mergeRules(parent.visibilityRules, section.visibilityRules),
                )
            },
        children = children.map { it.inheritRulesFrom(parent) },
    )
}

internal fun List<TrackerLocation>.resolveSectionReferences(
    diagnostics: MutableList<String>,
    logger: PopLogger,
): List<TrackerLocation> {
    val locations = linkedMapOf<String, TrackerLocation>()
    forEach { locations.index(it, "") }
    val unresolvedReferences = mutableSetOf<String>()

    // Tracker::getLocationAndSection selects a parent before matching the section.
    // An unnamed section uses a trailing slash. A ref is a path, not an @ rule.
    fun target(reference: String): TrackerLocationSection? {
        val split = reference.lastIndexOf('/')
        if (split < 0) return null
        val parent = reference.substring(0, split)
        val name = reference.substring(split + 1)
        val location =
            locations[parent]
                ?: locations.entries
                    .firstOrNull { (path, candidate) ->
                        if ('/' in parent) path.endsWith("/$parent") else candidate.name == parent
                    }
                    ?.value
        return location?.sections?.firstOrNull { (if (it.isUnnamed) "" else it.name) == name }
    }

    fun resolve(location: TrackerLocation): TrackerLocation =
        location.copy(
            sections =
                location.sections.map { section ->
                    val reference = section.ref ?: return@map section
                    val target = target(reference)
                    if (target == null) {
                        unresolvedReferences += reference
                        section
                    } else {
                        section.copy(
                            // A PopTracker ref is an alias, not a second logical check. Keep
                            // the target identity so every presentation uses its canonical
                            // completion state and Checks-tab row.
                            fullId = target.fullId,
                            name =
                                if (target.isUnnamed && !section.isUnnamed) section.name
                                else target.name,
                            itemCount = target.itemCount,
                            hostedItems = target.hostedItems,
                            clearAsGroup = target.clearAsGroup,
                            accessRules = target.accessRules,
                            visibilityRules = target.visibilityRules,
                            sequenceBreak = target.sequenceBreak,
                            mappedLocationIds = target.mappedLocationIds,
                            isReferenceResolved = true,
                        )
                    }
                },
            children = location.children.map(::resolve),
        )

    return map(::resolve).also {
        unresolvedReferences.forEach { reference ->
            logger.warn("Could not resolve referenced location section: $reference")
            diagnostics += "Could not resolve referenced location section: $reference"
        }
    }
}
