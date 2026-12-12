package com.mealth.app.feature.auth

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import com.mealth.app.core.designsystem.theme.MealthTheme
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35], application = android.app.Application::class)
class VerifyScreenTest {
    @get:Rule
    val compose = createComposeRule()

    @Test
    fun `shows the countdown instead of resend while waiting`() {
        compose.setContent {
            MealthTheme { VerifyScreen(VerifyUiState("a••••@example.com", resendInSeconds = 18), {}, {}, {}, {}) }
        }
        compose.onNodeWithTag("resend-countdown").performScrollTo().assertIsDisplayed()
        compose.onNodeWithText("You can request a new code in 18 s").assertExists()
        compose.onNodeWithTag("resend").assertDoesNotExist()
        compose.onNodeWithText("Verify").assertIsNotEnabled()
    }

    @Test
    fun `typed digits reach the view model and resend is offered when allowed`() {
        val typed = mutableListOf<String>()
        var resends = 0
        compose.setContent {
            MealthTheme {
                VerifyScreen(VerifyUiState("a••••@example.com"), { typed += it }, {}, { resends++ }, {})
            }
        }
        compose.onNodeWithTag("otp").performTextInput("123456")
        compose.onNodeWithTag("resend").performScrollTo().performClick()

        assertEquals("123456", typed.last())
        assertEquals(1, resends)
    }
}
