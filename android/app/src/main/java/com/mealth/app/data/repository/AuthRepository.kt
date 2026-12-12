package com.mealth.app.data.repository

import android.os.Build
import com.mealth.app.BuildConfig
import com.mealth.app.core.common.AppResult
import com.mealth.app.core.common.map
import com.mealth.app.core.network.apiCall
import com.mealth.app.core.session.SessionStore
import com.mealth.app.core.session.SessionTerminator
import com.mealth.app.core.session.SignOutReason
import com.mealth.app.core.session.StoredSession
import com.mealth.app.data.remote.MealthApi
import com.mealth.app.data.remote.dto.DeviceInfoDto
import com.mealth.app.data.remote.dto.OtpRequestDto
import com.mealth.app.data.remote.dto.OtpVerifyDto
import com.mealth.app.data.remote.dto.RecoveryRequestDto
import com.mealth.app.data.remote.dto.SignInDto
import com.mealth.app.data.remote.dto.UserDto
import com.mealth.app.data.remote.dto.UserUpdateDto
import com.mealth.app.domain.model.DeviceSession
import com.mealth.app.domain.model.OtpChallenge
import com.mealth.app.domain.model.UserProfile
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.serialization.json.Json

data class SignInResult(val needsProfile: Boolean)

@Singleton
class AuthRepository @Inject constructor(
    private val api: MealthApi,
    private val json: Json,
    private val store: SessionStore,
    private val terminator: SessionTerminator,
) {
    val sessionState = store.state

    private val mutableProfileRequired = MutableStateFlow(false)

    /** True after signing in to an account that has no display name yet. */
    val profileRequired: StateFlow<Boolean> = mutableProfileRequired.asStateFlow()

    suspend fun requestCode(identifier: String): AppResult<OtpChallenge> = apiCall(json) {
        api.requestOtp(OtpRequestDto(identifier.trim())).let {
            OtpChallenge(
                it.challengeId,
                it.channel,
                it.destinationMasked,
                it.expiresInSeconds,
                it.resendAvailableInSeconds,
            )
        }
    }

    suspend fun verifyCode(challengeId: String, code: String): AppResult<SignInResult> = apiCall(json) {
        api.verifyOtp(OtpVerifyDto(challengeId, code, device())).also(::persist).let { SignInResult(it.needsProfile) }
    }

    suspend fun recover(identifier: String, recoveryCode: String): AppResult<SignInResult> = apiCall(json) {
        api.recover(RecoveryRequestDto(identifier.trim(), recoveryCode.trim(), device()))
            .also(::persist)
            .let { SignInResult(it.needsProfile) }
    }

    suspend fun me(): AppResult<UserProfile> = apiCall(json) { api.me().toDomain() }

    suspend fun saveDisplayName(name: String): AppResult<UserProfile> =
        apiCall(json) { api.updateMe(UserUpdateDto(name.trim())).toDomain() }
            .also { if (it is AppResult.Success) mutableProfileRequired.value = false }

    suspend fun generateRecoveryCodes(): AppResult<List<String>> = apiCall(json) { api.generateRecoveryCodes().codes }

    suspend fun devices(): AppResult<List<DeviceSession>> = apiCall(json) {
        api.devices().map { DeviceSession(it.id, it.deviceName, it.lastActiveAt, it.current) }
    }

    suspend fun revokeDevice(id: String): AppResult<Unit> = apiCall(json) { api.revokeDevice(id) }

    suspend fun revokeOtherDevices(): AppResult<Int> = apiCall(json) { api.revokeOtherDevices() }.map { it.revoked }

    /** Signs out on the server when reachable, and always clears everything locally. */
    suspend fun signOut(): AppResult<Unit> {
        val result = apiCall(json) { api.logout() }
        terminator.end(SignOutReason.UserSignedOut)
        return if (result is AppResult.Failure) AppResult.Success(Unit) else result
    }

    private fun persist(dto: SignInDto) {
        mutableProfileRequired.value = dto.needsProfile
        store.save(
            StoredSession(
                userId = dto.userId,
                sessionId = dto.sessionId,
                accessToken = dto.accessToken,
                accessTokenExpiresAt = dto.accessTokenExpiresAt,
                refreshToken = dto.refreshToken,
                refreshTokenExpiresAt = dto.refreshTokenExpiresAt,
            ),
        )
    }

    private fun device() = DeviceInfoDto(
        deviceName = listOfNotNull(Build.MANUFACTURER, Build.MODEL).joinToString(" ").ifBlank {
            "Android device"
        }.take(100),
        platform = "android",
        appVersion = BuildConfig.VERSION_NAME,
    )
}

private fun UserDto.toDomain() = UserProfile(id, displayName, activeFamilyId, identities.map { it.masked })
