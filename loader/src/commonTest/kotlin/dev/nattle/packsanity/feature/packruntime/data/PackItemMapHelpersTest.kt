package dev.nattle.packsanity.feature.packruntime.data

import dev.nattle.packsanity.core.json.PopJson
import dev.nattle.packsanity.core.logging.NoOpPopLogger
import kotlin.test.Test
import kotlin.test.assertEquals

class PackItemMapHelpersTest {
    @Test
    fun excludesInlineAndNamedHeadersOfMapPagesWithoutDroppingTrackerInventory() {
        val layout =
            PopJson.parseToJsonElement(
                """{
          "tracker_default":{"type":"tabbed","tabs":[
            {"title":"Tracker","content":{"type":"layout","key":"tracker"}},
            {"title":"Events","content":{"type":"layout","key":"events"}}]},
          "tracker":{"type":"dock","content":[
            {"type":"itemgrid","rows":[["sword"]]},
            {"type":"group","header":"Legend","content":{"type":"map","maps":["legend"]}},
            {"type":"tabbed","tabs":[
              {"title":"Inline","content":{"type":"dock","content":[
                {"type":"itemgrid","rows":[["inline-helper"]]},
                {"type":"map","maps":["one"]}]}},
              {"title":"Named","content":{"type":"layout","key":"map-page"}}
            ]}]},
          "map-page":{"type":"dock","content":[
            {"type":"layout","key":"header"},{"type":"map","maps":["two"]}]},
          "header":{"type":"itemgrid","rows":[["named-helper"]]},
          "events":{"type":"itemgrid","rows":[["event"]]}
        }"""
            )
        val groups = extractItemLayoutGroups(listOf(layout), NoOpPopLogger)
        assertEquals(listOf("sword", "event"), groups.flatMap { it.rows.flatten() })
    }
}
