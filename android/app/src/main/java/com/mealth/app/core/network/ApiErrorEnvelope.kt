package com.mealth.app.core.network

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/** Mirrors the backend's standard error response (docs/api/API_CONVENTIONS.md). */
@Serializable
data class ApiErrorEnvelope(val error: ApiErrorBody)

@Serializable
data class ApiErrorBody(
    val code: String,
    val message: String,
    val details: List<ApiErrorDetail> = emptyList(),
    @SerialName("request_id") val requestId: String? = null,
)

@Serializable
data class ApiErrorDetail(val field: String? = null, val message: String, val type: String? = null)
