package com.mealth.app.data.remote

import com.mealth.app.data.remote.dto.ActiveFamilyDto
import com.mealth.app.data.remote.dto.ApiHealthDto
import com.mealth.app.data.remote.dto.DeviceDto
import com.mealth.app.data.remote.dto.FamilyDetailDto
import com.mealth.app.data.remote.dto.FamilyNameDto
import com.mealth.app.data.remote.dto.FamilySummaryDto
import com.mealth.app.data.remote.dto.InvitationCreateDto
import com.mealth.app.data.remote.dto.InvitationDto
import com.mealth.app.data.remote.dto.MemberCreateDto
import com.mealth.app.data.remote.dto.MemberDto
import com.mealth.app.data.remote.dto.MembershipDto
import com.mealth.app.data.remote.dto.MembershipUpdateDto
import com.mealth.app.data.remote.dto.OtpChallengeDto
import com.mealth.app.data.remote.dto.OtpRequestDto
import com.mealth.app.data.remote.dto.OtpVerifyDto
import com.mealth.app.data.remote.dto.RecoveryCodesDto
import com.mealth.app.data.remote.dto.RecoveryRequestDto
import com.mealth.app.data.remote.dto.RevokedCountDto
import com.mealth.app.data.remote.dto.SignInDto
import com.mealth.app.data.remote.dto.TransferOwnershipDto
import com.mealth.app.data.remote.dto.UserDto
import com.mealth.app.data.remote.dto.UserUpdateDto
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Path

/**
 * Mealth REST API, version 1. Paths are relative to BuildConfig.API_BASE_URL.
 *
 * Authenticated calls get their bearer token from AuthInterceptor; the endpoints listed in
 * [AuthPaths.PUBLIC] are sent without one. Family IDs sent here are always re-checked by the
 * server against the caller's memberships.
 */
interface MealthApi {
    @GET("api/v1/health")
    suspend fun getHealth(): ApiHealthDto

    // --- auth ---------------------------------------------------------------------------
    @POST("api/v1/auth/otp/request")
    suspend fun requestOtp(@Body body: OtpRequestDto): OtpChallengeDto

    @POST("api/v1/auth/otp/verify")
    suspend fun verifyOtp(@Body body: OtpVerifyDto): SignInDto

    @POST("api/v1/auth/recovery")
    suspend fun recover(@Body body: RecoveryRequestDto): SignInDto

    @POST("api/v1/auth/logout")
    suspend fun logout()

    // --- user & devices -----------------------------------------------------------------
    @GET("api/v1/users/me")
    suspend fun me(): UserDto

    @PATCH("api/v1/users/me")
    suspend fun updateMe(@Body body: UserUpdateDto): UserDto

    @PUT("api/v1/users/me/active-family")
    suspend fun setActiveFamily(@Body body: ActiveFamilyDto): UserDto

    @POST("api/v1/users/me/recovery-codes")
    suspend fun generateRecoveryCodes(): RecoveryCodesDto

    @GET("api/v1/devices")
    suspend fun devices(): List<DeviceDto>

    @DELETE("api/v1/devices/{id}")
    suspend fun revokeDevice(@Path("id") id: String)

    @POST("api/v1/devices/revoke-others")
    suspend fun revokeOtherDevices(): RevokedCountDto

    // --- families -----------------------------------------------------------------------
    @GET("api/v1/families")
    suspend fun families(): List<FamilySummaryDto>

    @POST("api/v1/families")
    suspend fun createFamily(@Body body: FamilyNameDto): FamilyDetailDto

    @GET("api/v1/families/{id}")
    suspend fun family(@Path("id") id: String): FamilyDetailDto

    @PATCH("api/v1/families/{id}")
    suspend fun renameFamily(@Path("id") id: String, @Body body: FamilyNameDto): FamilyDetailDto

    @POST("api/v1/families/{id}/transfer-ownership")
    suspend fun transferOwnership(@Path("id") id: String, @Body body: TransferOwnershipDto): FamilyDetailDto

    @POST("api/v1/families/{id}/leave")
    suspend fun leaveFamily(@Path("id") id: String)

    @GET("api/v1/families/{id}/members")
    suspend fun members(@Path("id") familyId: String): List<MemberDto>

    @POST("api/v1/families/{id}/members")
    suspend fun createMember(@Path("id") familyId: String, @Body body: MemberCreateDto): MemberDto

    @GET("api/v1/families/{id}/memberships")
    suspend fun memberships(@Path("id") familyId: String): List<MembershipDto>

    @PATCH("api/v1/families/{id}/memberships/{membershipId}")
    suspend fun updateMembership(
        @Path("id") familyId: String,
        @Path("membershipId") membershipId: String,
        @Body body: MembershipUpdateDto,
    ): MembershipDto

    @DELETE("api/v1/families/{id}/memberships/{membershipId}")
    suspend fun revokeMembership(@Path("id") familyId: String, @Path("membershipId") membershipId: String)

    @GET("api/v1/families/{id}/invitations")
    suspend fun familyInvitations(@Path("id") familyId: String): List<InvitationDto>

    @POST("api/v1/families/{id}/invitations")
    suspend fun invite(@Path("id") familyId: String, @Body body: InvitationCreateDto): InvitationDto

    @DELETE("api/v1/families/{id}/invitations/{invitationId}")
    suspend fun revokeInvitation(@Path("id") familyId: String, @Path("invitationId") invitationId: String)

    @GET("api/v1/invitations")
    suspend fun myInvitations(): List<InvitationDto>

    @POST("api/v1/invitations/{id}/accept")
    suspend fun acceptInvitation(@Path("id") id: String): InvitationDto

    @POST("api/v1/invitations/{id}/decline")
    suspend fun declineInvitation(@Path("id") id: String): InvitationDto
}

object AuthPaths {
    /** Endpoints that must never carry a bearer token or trigger a token refresh. */
    val PUBLIC = setOf(
        "/api/v1/health",
        "/api/v1/auth/otp/request",
        "/api/v1/auth/otp/verify",
        "/api/v1/auth/recovery",
        "/api/v1/auth/token/refresh",
    )
}
