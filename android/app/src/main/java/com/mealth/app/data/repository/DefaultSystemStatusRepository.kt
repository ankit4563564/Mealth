package com.mealth.app.data.repository

import com.mealth.app.core.common.AppResult
import com.mealth.app.core.common.IoDispatcher
import com.mealth.app.core.common.map
import com.mealth.app.core.network.apiCall
import com.mealth.app.data.remote.MealthApi
import com.mealth.app.domain.model.ServerStatus
import com.mealth.app.domain.repository.SystemStatusRepository
import javax.inject.Inject
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json

class DefaultSystemStatusRepository @Inject constructor(
    private val api: MealthApi,
    private val json: Json,
    @IoDispatcher private val ioDispatcher: CoroutineDispatcher,
) : SystemStatusRepository {
    override suspend fun getServerStatus(): AppResult<ServerStatus> = withContext(ioDispatcher) {
        apiCall(json) { api.getHealth() }.map { it.toDomain() }
    }
}
