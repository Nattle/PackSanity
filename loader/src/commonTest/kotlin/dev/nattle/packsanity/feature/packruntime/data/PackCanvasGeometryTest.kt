package dev.nattle.packsanity.feature.packruntime.data

import dev.nattle.packsanity.core.json.PopJson
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNotNull
import kotlin.test.assertNull

class PackCanvasGeometryTest {
    @Test
    fun preservesCoordinatesSizesAndStableDepthOrderWithoutTablePinning() {
        val canvas =
            PopJson.parseToJsonElement(
                """{"type":"canvas","width":417,"height":155,"content":[
          {"type":"item","item":"path-a","width":417,"height":155,"canvas_depth":1},
          {"type":"item","item":"background","width":417,"height":155,"canvas_depth":0},
          {"type":"item","item":"path-b","width":417,"height":155,"canvas_depth":1},
          {"type":"item","item":"small","canvas_left":64,"canvas_top":9,"width":20,"height":30,"canvas_depth":2}
        ]}"""
            )
        val grid = assertNotNull(PopTrackerItemGridParser(emptyMap()).parse(canvas))
        assertEquals(417, grid.width)
        assertEquals(155, grid.height)
        assertEquals(listOf("background", "path-a", "path-b", "small"), grid.cells.map { it.code })
        assertEquals(listOf(0, 1, 1, 2), grid.cells.map { it.depth })
        assertEquals(
            listOf(64, 9, 20, 30),
            grid.cells.last().let { listOf(it.x, it.y, it.width, it.height) },
        )
        assertEquals(0, grid.frozenRowsHeight)
        assertNull(PopTrackerItemGridParser(emptyMap()).parse(canvas, includeCanvases = false))
    }
}
