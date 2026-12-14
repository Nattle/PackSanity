package dev.nattle.packsanity.cli

import dev.nattle.packsanity.core.files.JvmDirectoryPackageArchive
import dev.nattle.packsanity.core.files.JvmZipPackageArchive
import dev.nattle.packsanity.core.logging.NoOpPopLogger
import dev.nattle.packsanity.feature.packruntime.data.*
import dev.nattle.packsanity.feature.packruntime.domain.LuaPackRuntimeFactory
import dev.nattle.packsanity.feature.packruntime.domain.model.*
import dev.nattle.packsanity.feature.universaltracker.data.InspectionResult
import dev.nattle.packsanity.feature.universaltracker.data.UniversalTrackerApWorldInspector
import dev.nattle.packsanity.feature.universaltracker.domain.UniversalTrackerPackage
import dev.nattle.packsanity.runtime.NativeLuaPackRuntime
import java.io.File
import javax.imageio.ImageIO
import kotlin.system.exitProcess
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.*

private val json = Json { prettyPrint = true }

private fun JsonObject.string(key: String) = getValue(key).jsonPrimitive.content

private fun JsonObject.number(key: String) = getValue(key).jsonPrimitive.long

private fun JsonObject.int(key: String) = getValue(key).jsonPrimitive.int

private fun sections(locations: List<TrackerLocation>): List<TrackerLocationSection> =
    locations.flatMap {
        it.sections + sections(it.children)
    }

private fun locationIds(locations: List<TrackerLocation>): Set<String> =
    locations.flatMap { listOf(it.id) + locationIds(it.children) }.toSet()

private fun strings(values: Iterable<String>) = JsonArray(values.map(::JsonPrimitive))

fun main(args: Array<String>) = runBlocking {
    try {
        if (args.firstOrNull() == "inspect-world") {
            val file =
                File(args.getOrNull(1) ?: error("inspect-world requires an APWorld path"))
                    .absoluteFile
            val inspector =
                UniversalTrackerApWorldInspector(
                    NoOpPopLogger,
                    UniversalTrackerPackage.RUNTIME_ARCHIPELAGO_VERSION,
                    UniversalTrackerPackage.SUPPORTED_APWORLD_CONTAINER_VERSION,
                )
            when (
                val inspection =
                    inspector.inspect(
                        JvmZipPackageArchive(file, stripCommonRoot = false),
                        file.name,
                        file.path,
                    )
            ) {
                is InspectionResult.Ready ->
                    println(
                        buildJsonObject {
                            put("status", "ready")
                            put("root", inspection.world.rootPath)
                            put(
                                "game",
                                inspection.world.manifest?.game?.let(::JsonPrimitive) ?: JsonNull,
                            )
                            put("requirements", strings(inspection.declaredRequirements))
                        }
                    )
                is InspectionResult.Incompatible ->
                    error("${inspection.diagnostic.code}: ${inspection.diagnostic.message}")
            }
            return@runBlocking
        }
        require(args.isNotEmpty()) {
            "usage: test-pack.sh PACK [--variant UID | --all-variants] [--fixture JSON] [--strict] [--json] [--verbose]"
        }
        val file = File(args[0]).absoluteFile
        require(file.exists()) { "Pack does not exist: $file" }
        var variant: String? = null
        var fixture: JsonObject? = null
        var all = false
        var strict = false
        var jsonOutput = false
        var verbose = false
        var index = 1
        while (index < args.size) {
            when (val option = args[index++]) {
                "--variant" ->
                    variant = args.getOrNull(index++) ?: error("--variant requires a UID")
                "--fixture" ->
                    fixture =
                        Json.parseToJsonElement(
                                File(args.getOrNull(index++) ?: error("--fixture requires a path"))
                                    .readText()
                            )
                            .jsonObject
                "--all-variants" -> all = true
                "--json" -> jsonOutput = true
                "--verbose" -> verbose = true
                "--strict" -> strict = true
                else -> error("Unknown option: $option")
            }
        }
        require(!all || variant == null) { "Choose --variant or --all-variants" }
        val archive =
            if (file.isDirectory) JvmDirectoryPackageArchive(file) else JvmZipPackageArchive(file)
        val parser =
            PackSanityPackParser(logger = NoOpPopLogger) { bytes ->
                val image = ImageIO.read(bytes.inputStream())
                image != null &&
                    (0 until image.height).all { y ->
                        (0 until image.width).all { x -> image.getRGB(x, y) ushr 24 == 0 }
                    }
            }
        val manifest = parser.loadPack(archive).getOrThrow()
        val variants =
            if (all)
                manifest.variants.map { it.uid }.ifEmpty { listOf(manifest.defaultVariantUid()) }
            else listOf(variant ?: manifest.defaultVariantUid())
        variant?.let { selected ->
            require(
                (manifest.variants.isEmpty() && selected == manifest.defaultVariantUid()) ||
                    manifest.variants.any { it.uid == selected }
            ) {
                "Unknown variant: $selected"
            }
        }
        val summary = PackSummary(strict)
        if (!jsonOutput) println(file.name)
        suspend fun checkVariant(uid: String): JsonObject {
            val loaded =
                LuaTrackerPackageLoader(
                        parser,
                        LuaPackRuntimeLoader(
                            runtimeFactory = LuaPackRuntimeFactory { checkerRuntime(verbose) }
                        ),
                    )
                    .load(archive, uid)
                    .getOrThrow()
            val session = loaded.luaSession
            try {
                val callbackErrors = linkedSetOf<String>()
                fixture?.get("events")?.jsonArray?.forEach { raw ->
                    val event = raw.jsonObject
                    when (val type = event.string("type")) {
                        "connected" ->
                            session.updateArchipelagoIdentity(
                                playerNumber = event.int("player"),
                                teamNumber = event["team"]?.jsonPrimitive?.int ?: 0,
                                seed = event["seed"]?.jsonPrimitive?.contentOrNull,
                                playerAliases =
                                    event["player_aliases"]
                                        ?.jsonObject
                                        .orEmpty()
                                        .mapKeys { it.key.toInt() }
                                        .mapValues { it.value.jsonPrimitive.content },
                                playerGames =
                                    event["player_games"]
                                        ?.jsonObject
                                        .orEmpty()
                                        .mapKeys { it.key.toInt() }
                                        .mapValues { it.value.jsonPrimitive.content },
                                missingLocationIds =
                                    event["missing_locations"]
                                        ?.jsonArray
                                        ?.map { it.jsonPrimitive.long }
                                        ?.toSet(),
                                checkedLocationIds =
                                    event["checked_locations"]
                                        ?.jsonArray
                                        ?.map { it.jsonPrimitive.long }
                                        ?.toSet(),
                            )
                        "clear" ->
                            session.dispatchClear(event["slot_data"] ?: JsonObject(emptyMap()))
                        "item" ->
                            session.dispatchItem(
                                event.int("index"),
                                event.number("item"),
                                event.string("name"),
                                event.int("player"),
                            )
                        "location" ->
                            session.dispatchLocation(event.number("location"), event.string("name"))
                        "scout" ->
                            session.dispatchScout(
                                event.number("location"),
                                event.string("location_name"),
                                event.number("item"),
                                event.string("item_name"),
                                event.int("player"),
                            )
                        "retrieved" ->
                            session.dispatchRetrieved(event.string("key"), event.getValue("value"))
                        "set_reply" ->
                            session.dispatchSetReply(
                                event.string("key"),
                                event.getValue("value"),
                                event["old_value"],
                            )
                        "bounced" -> session.dispatchBounced(event.getValue("packet"))
                        else -> error("Unknown fixture event type: $type")
                    }
                    session.runFrame()
                    callbackErrors += session.drainCallbackErrors()
                }
                session.runFrame()
                // Reparse actual registrations after callbacks, including replacement layouts.
                val model = loaded.resolver.resolve(session.registeredPaths())
                val locationSections = sections(model.locations)
                val mappings = mutableMapOf<String, MutableSet<String>>()
                locationSections.forEach { section ->
                    section.mappedLocationIds.forEach { id ->
                        mappings.getOrPut(id.toString()) { mutableSetOf() }.add(section.fullId)
                    }
                }
                val highlights = session.locationHighlights()
                // A highlight target absent from the registered model reveals hint/name mismatches.
                val sectionIds =
                    locationSections.mapTo(mutableSetOf()) { it.fullId.removePrefix("@") }
                val unknownHighlights =
                    highlights
                        .filter { (key, value) ->
                            value != 0 &&
                                key.removePrefix("@") !in sectionIds &&
                                key !in locationIds(model.locations)
                        }
                        .keys
                if (unknownHighlights.isNotEmpty()) {
                    summary.errors.add(uid, "Highlight targets do not resolve: $unknownHighlights")
                }
                val providers =
                    fixture
                        ?.get("expect")
                        ?.jsonObject
                        ?.get("providerCounts")
                        ?.jsonObject
                        .orEmpty()
                        .keys
                        .associateWith(session::providerCountForCode)
                // Provider lookups can also invoke pack callbacks. Drain after the last query.
                callbackErrors += session.drainCallbackErrors()
                val diagnostics =
                    model.diagnostics + callbackErrors.map { "Pack callback failed: $it" }
                val report = buildJsonObject {
                    put("variant", uid)
                    put("game", model.pack.gameName)
                    put("items", model.items.size)
                    put("maps", model.maps.size)
                    put("sections", locationSections.size)
                    put("diagnostics", strings(diagnostics))
                    put(
                        "registeredFiles",
                        strings(session.registeredPaths().events.map { it.path }),
                    )
                    put(
                        "mappedLocations",
                        JsonObject(mappings.mapValues { strings(it.value.sorted()) }),
                    )
                    put("highlights", JsonObject(highlights.mapValues { JsonPrimitive(it.value) }))
                    put(
                        "providerCounts",
                        JsonObject(providers.mapValues { JsonPrimitive(it.value) }),
                    )
                    put(
                        "unresolvedReferences",
                        strings(
                            locationSections.filterNot { it.isReferenceResolved }.map { it.fullId }
                        ),
                    )
                    put(
                        "missingImages",
                        strings(
                            model.maps
                                .mapNotNull { it.imagePath }
                                .filter { !archive.exists(it, uid) }
                        ),
                    )
                }
                diagnostics.forEach { summary.warnings.add(uid, it) }
                // Both lists normally have detailed parser diagnostics. Keep strict mode
                // effective even when the parser supplies only the underlying model flags.
                if (model.diagnostics.isEmpty()) {
                    report.getValue("missingImages").jsonArray.forEach {
                        summary.warnings.add(uid, "Missing map image: ${it.jsonPrimitive.content}")
                    }
                    locationSections
                        .filterNot { it.isReferenceResolved }
                        .forEach {
                            summary.warnings.add(uid, "Unresolved section: ${it.ref}")
                        }
                }
                val expected = fixture?.get("expect")?.jsonObject.orEmpty()
                for ((key, value) in expected) {
                    val actual = report[key] ?: error("Unsupported expectation: $key")
                    if (value is JsonObject) {
                        for ((entry, wanted) in value) if (actual.jsonObject[entry] != wanted) {
                            summary.errors.add(
                                uid,
                                "$key.$entry mismatch: expected $wanted, actual ${actual.jsonObject[entry]}",
                            )
                        }
                    } else if (actual != value) {
                        summary.errors.add(uid, "$key mismatch: expected $value, actual $actual")
                    }
                }
                return report
            } finally {
                session.close()
            }
        }
        val reports = variants.mapNotNull { uid ->
            val report =
                try {
                    checkVariant(uid)
                } catch (failure: Exception) {
                    summary.errors.add(uid, failure.message ?: failure.javaClass.simpleName)
                    null
                }
            if (!jsonOutput) {
                val status = if (summary.failedVariant(uid)) "FAIL" else "PASS"
                val counts =
                    report
                        ?.let {
                            "  ${it["items"]} items, ${it["maps"]} maps, ${it["sections"]} sections"
                        }
                        .orEmpty()
                println("$status  ${uid.ifBlank { "default" }}$counts")
            }
            report
        }
        summary.collectNativeMessages()
        if (jsonOutput) {
            val result = buildJsonObject {
                put("status", if (summary.failed) "failed" else "passed")
                put("pack", file.path)
                if (summary.strictFailure) put("strictFailure", true)
                if (summary.errors.size > 0) put("errors", strings(summary.errors.lines()))
                if (summary.warnings.size > 0) put("warnings", strings(summary.warnings.lines()))
                if (summary.compatibility.size > 0)
                    put("compatibilityNotes", strings(summary.compatibility.lines()))
                put("variants", JsonArray(reports))
            }
            println(json.encodeToString(JsonObject.serializer(), result))
        }
        if (!jsonOutput || summary.failed) summary.printReport()
        if (summary.failed) exitProcess(1)
    } catch (error: Throwable) {
        if (args.firstOrNull() == "inspect-world") System.err.println("FAIL ${error.message}")
        else
            PackSummary().apply {
                errors.add(null, error.message ?: error.javaClass.simpleName)
                printReport()
            }
        exitProcess(1)
    }
}

// Keep the embedded runtime's output policy unchanged. Preserve __tostring side effects.
private fun checkerRuntime(verbose: Boolean): NativeLuaPackRuntime {
    val runtime = NativeLuaPackRuntime()
    if (!verbose) {
        try {
            runtime.execute(
                """
                local convert, argument = tostring, select
                function print(...)
                    for i = 1, argument('#', ...) do convert(argument(i, ...)) end
                end
                """
                    .trimIndent(),
                "@packsanity/cli.lua",
            )
        } catch (failure: Throwable) {
            runtime.close()
            throw failure
        }
    }
    return runtime
}
