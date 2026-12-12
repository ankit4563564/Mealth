package com.mealth.app.domain.repository

import com.mealth.app.core.common.AppResult
import com.mealth.app.domain.model.ServerStatus

interface SystemStatusRepository {
    suspend fun getServerStatus(): AppResult<ServerStatus>
}
