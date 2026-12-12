package com.mealth.app.data.remote

import com.mealth.app.data.remote.dto.ApiHealthDto
import retrofit2.http.GET

/** Mealth REST API, version 1. Paths are relative to BuildConfig.API_BASE_URL. */
interface MealthApi {
    @GET("api/v1/health")
    suspend fun getHealth(): ApiHealthDto
}
