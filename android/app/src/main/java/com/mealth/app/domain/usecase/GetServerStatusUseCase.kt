package com.mealth.app.domain.usecase

import com.mealth.app.core.common.AppResult
import com.mealth.app.domain.model.ServerStatus
import com.mealth.app.domain.repository.SystemStatusRepository
import javax.inject.Inject

class GetServerStatusUseCase @Inject constructor(private val repository: SystemStatusRepository) {
    suspend operator fun invoke(): AppResult<ServerStatus> = repository.getServerStatus()
}
