package com.mealth.app.data.remote.dto

import com.mealth.app.domain.model.ServerStatus
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class ApiHealthDto(
    val status: String,
    val service: String,
    val version: String,
    @SerialName("api_version") val apiVersion: String,
) {
    fun toDomain() = ServerStatus(serviceName = service, version = version, apiVersion = apiVersion)
}
