package com.mealth.app.data.remote

import com.mealth.app.data.remote.dto.ActiveFamilyDto
import com.mealth.app.data.remote.dto.ApiHealthDto
import com.mealth.app.data.remote.dto.DeviceDto
import com.mealth.app.data.remote.dto.DocumentDetailDto
import com.mealth.app.data.remote.dto.DocumentListDto
import com.mealth.app.data.remote.dto.DocumentUpdateDto
import com.mealth.app.data.remote.dto.FamilyDetailDto
import com.mealth.app.data.remote.dto.FamilyNameDto
import com.mealth.app.data.remote.dto.FamilySummaryDto
import com.mealth.app.data.remote.dto.HistoryDto
import com.mealth.app.data.remote.dto.InvitationCreateDto
import com.mealth.app.data.remote.dto.InvitationDto
import com.mealth.app.data.remote.dto.MemberCreateDto
import com.mealth.app.data.remote.dto.MemberDto
import com.mealth.app.data.remote.dto.MembershipDto
import com.mealth.app.data.remote.dto.MembershipUpdateDto
import com.mealth.app.data.remote.dto.OtpChallengeDto
import com.mealth.app.data.remote.dto.OtpRequestDto
import com.mealth.app.data.remote.dto.OtpVerifyDto
import com.mealth.app.data.remote.dto.PagesDto
import com.mealth.app.data.remote.dto.PartUrlDto
import com.mealth.app.data.remote.dto.PartUrlsRequestDto
import com.mealth.app.data.remote.dto.RecoveryCodesDto
import com.mealth.app.data.remote.dto.RecoveryRequestDto
import com.mealth.app.data.remote.dto.RevokedCountDto
import com.mealth.app.data.remote.dto.SignInDto
import com.mealth.app.data.remote.dto.SignedUrlDto
import com.mealth.app.data.remote.dto.TagsUpdateDto
import com.mealth.app.data.remote.dto.TransferOwnershipDto
import com.mealth.app.data.remote.dto.UploadCompleteDto
import com.mealth.app.data.remote.dto.UploadCreateDto
import com.mealth.app.data.remote.dto.UploadSessionDto
import com.mealth.app.data.remote.dto.UserDto
import com.mealth.app.data.remote.dto.UserUpdateDto
import com.mealth.app.data.remote.dto.VaultOverviewDto
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Path
import retrofit2.http.Query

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

    // --- medical vault ------------------------------------------------------------------
    // Uploads go straight to object storage through short-lived signed URLs; the API only
    // registers them, and the signed URLs are never sent to the API host.
    @POST("api/v1/families/{f}/documents/uploads")
    suspend fun startUpload(@Path("f") familyId: String, @Body body: UploadCreateDto): UploadSessionDto

    @GET("api/v1/families/{f}/documents/{d}/upload")
    suspend fun uploadStatus(@Path("f") familyId: String, @Path("d") documentId: String): UploadSessionDto

    @POST("api/v1/families/{f}/documents/{d}/upload/parts")
    suspend fun partUrls(
        @Path("f") familyId: String,
        @Path("d") documentId: String,
        @Body body: PartUrlsRequestDto,
    ): List<PartUrlDto>

    @POST("api/v1/families/{f}/documents/{d}/upload/complete")
    suspend fun completeUpload(
        @Path("f") familyId: String,
        @Path("d") documentId: String,
        @Body body: UploadCompleteDto,
    ): DocumentDetailDto

    @DELETE("api/v1/families/{f}/documents/{d}/upload")
    suspend fun cancelUpload(@Path("f") familyId: String, @Path("d") documentId: String)

    @Suppress("LongParameterList")
    @GET("api/v1/families/{f}/documents")
    suspend fun documents(
        @Path("f") familyId: String,
        @Query("member_id") memberId: String? = null,
        @Query("category") category: String? = null,
        @Query("tag") tag: String? = null,
        @Query("needs_attention") needsAttention: Boolean? = null,
        @Query("q") query: String? = null,
        @Query("sort") sort: String? = null,
        @Query("cursor") cursor: String? = null,
        @Query("limit") limit: Int? = null,
    ): DocumentListDto

    @GET("api/v1/families/{f}/documents/overview")
    suspend fun vaultOverview(@Path("f") familyId: String, @Query("member_id") memberId: String?): VaultOverviewDto

    @GET("api/v1/families/{f}/documents/{d}")
    suspend fun document(@Path("f") familyId: String, @Path("d") documentId: String): DocumentDetailDto

    @PATCH("api/v1/families/{f}/documents/{d}")
    suspend fun updateDocument(
        @Path("f") familyId: String,
        @Path("d") documentId: String,
        @Body body: DocumentUpdateDto,
    ): DocumentDetailDto

    @PUT("api/v1/families/{f}/documents/{d}/tags")
    suspend fun setTags(
        @Path("f") familyId: String,
        @Path("d") documentId: String,
        @Body body: TagsUpdateDto,
    ): List<String>

    @DELETE("api/v1/families/{f}/documents/{d}")
    suspend fun deleteDocument(@Path("f") familyId: String, @Path("d") documentId: String)

    @POST("api/v1/families/{f}/documents/{d}/restore")
    suspend fun restoreDocument(@Path("f") familyId: String, @Path("d") documentId: String): DocumentDetailDto

    @POST("api/v1/families/{f}/documents/{d}/reprocess")
    suspend fun reprocessDocument(@Path("f") familyId: String, @Path("d") documentId: String): DocumentDetailDto

    @GET("api/v1/families/{f}/documents/{d}/download")
    suspend fun downloadUrl(@Path("f") familyId: String, @Path("d") documentId: String): SignedUrlDto

    @GET("api/v1/families/{f}/documents/{d}/pages")
    suspend fun pages(@Path("f") familyId: String, @Path("d") documentId: String): PagesDto

    @GET("api/v1/families/{f}/documents/{d}/history")
    suspend fun history(@Path("f") familyId: String, @Path("d") documentId: String): HistoryDto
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
