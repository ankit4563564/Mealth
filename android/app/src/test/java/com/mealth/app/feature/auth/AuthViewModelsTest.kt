package com.mealth.app.feature.auth

import com.mealth.app.R
import com.mealth.app.core.common.UiText
import com.mealth.app.core.session.SessionState
import com.mealth.app.data.repository.AuthRepository
import com.mealth.app.testing.MainDispatcherRule
import com.mealth.app.testing.TestNetwork
import com.mealth.app.testing.errorBody
import com.mealth.app.testing.testJson
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder

@OptIn(ExperimentalCoroutinesApi::class)
class AuthViewModelsTest {
    @get:Rule
    val mainDispatcher = MainDispatcherRule()

    @get:Rule
    val folder = TemporaryFolder()

    private val server = MockWebServer()
    private lateinit var network: TestNetwork
    private lateinit var auth: AuthRepository

    @Before
    fun setUp() {
        server.start()
        network = TestNetwork(server, folder.root)
        auth = AuthRepository(network.api, testJson, network.store, network.terminator)
    }

    @After
    fun tearDown() = server.shutdown()

    private fun challenge(id: String = "challenge-1", resend: Int = 30) = MockResponse().setResponseCode(202).setBody(
        """{"challenge_id":"$id","channel":"sms","destination_masked":"+91 ••••• •3210",""" +
            """"expires_in_seconds":600,"resend_available_in_seconds":$resend}""",
    )

    private fun verifyViewModel(resend: Int = 30) =
        VerifyViewModel(VerifyArgs("+919876543210", "challenge-1", "+91 ••••• •3210", resend), auth)

    @Test
    fun `an implausible identifier shows validation and sends nothing`() = runTest {
        val viewModel = SignInViewModel(auth)
        viewModel.onIdentifierChange("12ab")
        viewModel.onSubmit()

        assertTrue(viewModel.uiState.value.showValidation)
        assertEquals(0, server.requestCount)
    }

    @Test
    fun `a valid phone number requests a code`() = runTest {
        server.enqueue(challenge())
        val viewModel = SignInViewModel(auth)
        viewModel.onIdentifierChange(" +91 98765 43210 ")
        viewModel.onSubmit()

        val sent = viewModel.uiState.first { it.sentChallenge != null }.sentChallenge!!
        assertEquals("challenge-1", sent.challengeId)
        assertEquals(30, sent.resendAvailableInSeconds)
        assertTrue(server.takeRequest().body.readUtf8().contains("+91 98765 43210"))
    }

    @Test
    fun `rate limiting tells the person how long to wait`() = runTest {
        server.enqueue(
            MockResponse().setResponseCode(429).setHeader("Retry-After", "120")
                .setBody(errorBody("rate_limited", "Too many codes requested.")),
        )
        val viewModel = SignInViewModel(auth)
        viewModel.onIdentifierChange("asha@example.com")
        viewModel.onSubmit()

        val error = viewModel.uiState.first { it.error != null }.error
        assertEquals(UiText.Plural(R.plurals.auth_rate_limited, 120), error)
    }

    @Test
    fun `resend counts down and is blocked until it reaches zero`() = runTest {
        val viewModel = verifyViewModel(resend = 30)
        assertEquals(30, viewModel.uiState.value.resendInSeconds)
        assertFalse(viewModel.uiState.value.canResend)

        viewModel.onResend()
        assertEquals(0, server.requestCount)

        advanceTimeBy(10_001)
        assertEquals(20, viewModel.uiState.value.resendInSeconds)
        advanceTimeBy(20_001)
        runCurrent()
        assertEquals(0, viewModel.uiState.value.resendInSeconds)
        assertTrue(viewModel.uiState.value.canResend)
    }

    @Test
    fun `resend issues a new challenge and restarts the countdown`() = runTest {
        server.enqueue(challenge(id = "challenge-2", resend = 60))
        val viewModel = verifyViewModel(resend = 0)
        viewModel.onResend()

        val state = viewModel.uiState.first { it.notice != null }
        assertEquals(UiText.Res(R.string.otp_resent), state.notice)
        assertTrue(state.resendInSeconds > 0)

        server.enqueue(
            MockResponse().setResponseCode(400).setBody(errorBody("otp_invalid", "Wrong.", "4 attempts left.")),
        )
        viewModel.onCodeChange("111111")
        viewModel.uiState.first { it.error != null }
        server.takeRequest()
        assertTrue(server.takeRequest().body.readUtf8().contains("challenge-2"))
    }

    @Test
    fun `a wrong code clears the field and keeps the challenge usable`() = runTest {
        server.enqueue(
            MockResponse().setResponseCode(400).setBody(errorBody("otp_invalid", "Wrong.", "4 attempts left.")),
        )
        val viewModel = verifyViewModel()

        viewModel.onCodeChange("12-34 56")

        val state = viewModel.uiState.first { it.error != null }
        assertEquals(UiText.Res(R.string.otp_wrong, listOf("4 attempts left.")), state.error)
        assertEquals("", state.code)
        assertFalse(state.challengeSpent)
        assertFalse(state.signedIn)
        assertTrue(server.takeRequest().body.readUtf8().contains("\"code\":\"123456\""))
    }

    @Test
    fun `an expired code marks the challenge spent`() = runTest {
        server.enqueue(MockResponse().setResponseCode(400).setBody(errorBody("otp_expired", "Expired.")))
        val viewModel = verifyViewModel()
        viewModel.onCodeChange("123456")

        val state = viewModel.uiState.first { it.error != null }
        assertTrue(state.challengeSpent)
        assertEquals(UiText.Res(R.string.otp_expired), state.error)
    }

    @Test
    fun `a correct code stores the session encrypted and signs in`() = runTest {
        server.enqueue(
            MockResponse().setBody(
                """{"access_token":"a1","access_token_expires_at":"2026-12-12T10:15:00Z","refresh_token":"r1",""" +
                    """"refresh_token_expires_at":"2027-01-11T10:00:00Z","session_id":"s1","user_id":"u1",""" +
                    """"is_new_user":true,"needs_profile":true}""",
            ),
        )
        val viewModel = verifyViewModel()
        viewModel.onCodeChange("654321")

        val state = viewModel.uiState.first { it.signedIn }
        assertTrue(state.needsProfile)
        assertEquals(SessionState.SignedIn("u1", "s1"), network.store.state.value)
        assertTrue(auth.profileRequired.value)
        assertNotNull(network.store.current())
    }

    @Test
    fun `sign out clears the device even when the server is unreachable`() = runTest {
        network.store.save(com.mealth.app.testing.storedSession())
        server.shutdown()

        auth.signOut()

        assertNull(network.store.current())
    }
}
