package com.mealth.app.data.remote.dto

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class DeviceInfoDto(
    @SerialName("device_name") val deviceName: String,
    val platform: String = "android",
    @SerialName("app_version") val appVersion: String? = null,
)

@Serializable
data class OtpRequestDto(val identifier: String)

@Serializable
data class OtpChallengeDto(
    @SerialName("challenge_id") val challengeId: String,
    val channel: String,
    @SerialName("destination_masked") val destinationMasked: String,
    @SerialName("expires_in_seconds") val expiresInSeconds: Int,
    @SerialName("resend_available_in_seconds") val resendAvailableInSeconds: Int,
)

@Serializable
data class OtpVerifyDto(
    @SerialName("challenge_id") val challengeId: String,
    val code: String,
    val device: DeviceInfoDto,
)

@Serializable
data class RefreshRequestDto(@SerialName("refresh_token") val refreshToken: String)

@Serializable
data class RecoveryRequestDto(
    val identifier: String,
    @SerialName("recovery_code") val recoveryCode: String,
    val device: DeviceInfoDto,
)

@Serializable
data class TokenPairDto(
    @SerialName("access_token") val accessToken: String,
    @SerialName("access_token_expires_at") val accessTokenExpiresAt: String,
    @SerialName("refresh_token") val refreshToken: String,
    @SerialName("refresh_token_expires_at") val refreshTokenExpiresAt: String,
    @SerialName("session_id") val sessionId: String,
) {
    override fun toString(): String = "TokenPairDto(sessionId=$sessionId, tokens=<redacted>)"
}

@Serializable
data class SignInDto(
    @SerialName("access_token") val accessToken: String,
    @SerialName("access_token_expires_at") val accessTokenExpiresAt: String,
    @SerialName("refresh_token") val refreshToken: String,
    @SerialName("refresh_token_expires_at") val refreshTokenExpiresAt: String,
    @SerialName("session_id") val sessionId: String,
    @SerialName("user_id") val userId: String,
    @SerialName("is_new_user") val isNewUser: Boolean,
    @SerialName("needs_profile") val needsProfile: Boolean,
) {
    override fun toString(): String = "SignInDto(userId=$userId, sessionId=$sessionId, tokens=<redacted>)"
}

@Serializable
data class IdentityDto(val kind: String, val masked: String)

@Serializable
data class UserDto(
    val id: String,
    @SerialName("display_name") val displayName: String? = null,
    val status: String,
    @SerialName("active_family_id") val activeFamilyId: String? = null,
    val identities: List<IdentityDto> = emptyList(),
)

@Serializable
data class UserUpdateDto(@SerialName("display_name") val displayName: String)

@Serializable
data class ActiveFamilyDto(@SerialName("family_id") val familyId: String?)

@Serializable
data class RecoveryCodesDto(val codes: List<String>)

@Serializable
data class DeviceDto(
    val id: String,
    @SerialName("device_name") val deviceName: String,
    val platform: String,
    @SerialName("last_active_at") val lastActiveAt: String,
    val current: Boolean,
)

@Serializable
data class RevokedCountDto(val revoked: Int)
