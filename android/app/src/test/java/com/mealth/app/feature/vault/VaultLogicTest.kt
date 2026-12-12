package com.mealth.app.feature.vault

import com.mealth.app.domain.model.DocumentCategory
import com.mealth.app.domain.model.DocumentState
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class VaultLogicTest {
    @Test
    fun `server status and stage become one progressive state`() {
        assertEquals(DocumentState.UPLOADING, DocumentState.from("uploading", null, false))
        assertEquals(DocumentState.UPLOADED, DocumentState.from("uploaded", "queued", false))
        assertEquals(DocumentState.READING, DocumentState.from("processing", "reading", false))
        assertEquals(DocumentState.CLASSIFYING, DocumentState.from("processing", "classifying", false))
        assertEquals(DocumentState.EXTRACTING, DocumentState.from("processing", "extracting", false))
        assertEquals(DocumentState.SEARCHABLE, DocumentState.from("processing", "indexing", true))
        assertEquals(DocumentState.PARTIALLY_PROCESSED, DocumentState.from("partial", "done", true))
        assertEquals(DocumentState.AWAITING_VERIFICATION, DocumentState.from("awaiting_review", "done", true))
        assertEquals(DocumentState.VERIFIED, DocumentState.from("verified", "done", true))
        assertEquals(DocumentState.FAILED, DocumentState.from("failed", null, false))
        assertTrue(DocumentState.READING.isWorking)
        assertFalse(DocumentState.FAILED.isWorking)
    }

    @Test
    fun `every server category is known and unknown ones are not guessed`() {
        val server = listOf(
            "prescription", "lab_report", "imaging_report", "consultation_note", "discharge_summary",
            "vaccination_record", "investigation_order", "referral", "medical_bill", "other",
        )
        assertEquals(server, DocumentCategory.entries.map { it.wire })
        assertNull(DocumentCategory.from("x-ray"))
    }

    @Test
    fun `tags are normalised like the server and invalid ones rejected`() {
        assertEquals(listOf("thyroid", "annual check"), parseTags(" Thyroid, annual check ,THYROID,"))
        assertEquals(emptyList<String>(), parseTags(""))
        assertNull(parseTags("ok, not/ok"))
        assertNull(parseTags((1..11).joinToString(",") { "t$it" }))
        assertNull(parseTags("a".repeat(31)))
    }

    @Test
    fun `dates must be real ISO dates`() {
        assertTrue(isIsoDate("2026-02-28"))
        assertFalse(isIsoDate("2026-02-30"))
        assertFalse(isIsoDate("14/03/2026"))
    }

    @Test
    fun `sizes are readable`() {
        assertEquals("512 B", formatSize(512))
        assertEquals("2 KB", formatSize(2048))
        assertEquals("1.5 MB", formatSize(1_572_864))
    }
}
