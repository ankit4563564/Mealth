package com.mealth.app.e2e

import com.mealth.app.core.common.AppError
import com.mealth.app.core.common.AppResult
import com.mealth.app.core.network.TokenRefresher
import com.mealth.app.data.remote.dto.FamilyNameDto
import com.mealth.app.data.remote.dto.InvitationCreateDto
import com.mealth.app.data.remote.dto.MembershipUpdateDto
import com.mealth.app.data.repository.AuthRepository
import com.mealth.app.testing.TestNetwork
import com.mealth.app.testing.testJson
import java.io.File
import java.util.UUID
import kotlinx.coroutines.runBlocking
import okhttp3.HttpUrl.Companion.toHttpUrl
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import retrofit2.HttpException

/**
 * Drives a running backend through the app's real networking, session and auth code.
 *
 * Opt-in: set MEALTH_E2E_BASE_URL (e.g. http://127.0.0.1:8000/) and MEALTH_E2E_OTP_LOG
 * (the API's log file, where the development OTP adapter writes codes). Never point this at
 * production: production refuses the development adapter, so no code would be readable.
 */
class BackendEndToEndTest {
    @get:Rule
    val folder = TemporaryFolder()

    private val baseUrl = System.getenv("MEALTH_E2E_BASE_URL")
    private val otpLog = System.getenv("MEALTH_E2E_OTP_LOG")

    private inner class Device(name: String) {
        val network = TestNetwork(baseUrl!!.toHttpUrl(), folder.newFolder(name))
        val auth = AuthRepository(network.api, testJson, network.store, network.terminator)
        val api = network.api

        fun signIn(identifier: String, displayName: String) = runBlocking {
            val before = File(otpLog!!).readLines().count { MARKER in it }
            val challenge = (auth.requestCode(identifier) as AppResult.Success).value
            val code = readCode(after = before)
            val result = auth.verifyCode(challenge.challengeId, code)
            assertTrue("verify failed: $result", result is AppResult.Success)
            if ((result as AppResult.Success).value.needsProfile) auth.saveDisplayName(displayName)
        }
    }

    private fun readCode(after: Int): String {
        repeat(50) {
            val lines = File(otpLog!!).readLines().filter { MARKER in it }
            if (lines.size > after) return Regex("code (\\d{6})").find(lines.last())!!.groupValues[1]
            Thread.sleep(100)
        }
        error("no development OTP appeared in the log")
    }

    private fun httpStatus(block: suspend () -> Unit): Int = runBlocking {
        try {
            block()
            200
        } catch (error: HttpException) {
            error.code()
        }
    }

    @Test
    fun `two people share one family with roles enforced by the server`() {
        assumeTrue("set MEALTH_E2E_BASE_URL and MEALTH_E2E_OTP_LOG to run", baseUrl != null && otpLog != null)
        val run = UUID.randomUUID().toString().take(8)
        val owner = Device("owner").apply { signIn("owner-$run@example.com", "Asha") }
        val relative = Device("relative").apply { signIn("relative-$run@example.com", "Ravi") }
        val outsider = Device("outsider").apply { signIn("outsider-$run@example.com", "Neha") }

        runBlocking {
            val family = owner.api.createFamily(FamilyNameDto("Sharma $run"))
            assertEquals("owner", family.role)
            owner.api.invite(family.id, InvitationCreateDto("relative-$run@example.com", "member"))

            val invitation = relative.api.myInvitations().single { it.familyId == family.id }
            relative.api.acceptInvitation(invitation.id)
            assertEquals("member", relative.api.families().single { it.id == family.id }.role)

            val ownerMembership = owner.api.memberships(family.id).single { it.displayName == "Asha" }
            // A standard member cannot change roles, and an outsider cannot even see the family.
            assertEquals(
                403,
                httpStatus {
                    relative.api.updateMembership(family.id, ownerMembership.id, MembershipUpdateDto(role = "member"))
                },
            )
            assertEquals(404, httpStatus { outsider.api.family(family.id) })
            assertEquals(404, httpStatus { outsider.api.memberships(family.id) })
            assertTrue(outsider.api.families().none { it.id == family.id })
        }

        // Rotation: the refresh token is replaced, and the old access token is no longer the current one.
        val before = owner.network.store.current()!!
        val refreshed = owner.network.refresher.refresh(before.accessToken)
        assertTrue(refreshed is TokenRefresher.Result.Refreshed)
        assertNotEquals(before.refreshToken, owner.network.store.current()!!.refreshToken)
        runBlocking { assertTrue(owner.api.families().isNotEmpty()) }

        // Sign-out revokes the session on the server and clears the device.
        val token = owner.network.store.current()!!.accessToken
        runBlocking { owner.auth.signOut() }
        assertNull(owner.network.store.current())
        val reuse = runBlocking {
            val stranger = Device("replay")
            stranger.network.store.save(before.copy(accessToken = token))
            stranger.auth.me()
        }
        assertTrue(reuse is AppResult.Failure && reuse.error == AppError.Unauthorized)
    }

    private companion object {
        const val MARKER = "DEVELOPMENT OTP"
    }
}
