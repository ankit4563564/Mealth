package com.mealth.app.core.database

import androidx.room.Dao
import androidx.room.Entity
import androidx.room.PrimaryKey
import androidx.room.Query
import androidx.room.Upsert
import kotlinx.coroutines.flow.Flow

/**
 * An upload the device is responsible for until the server has it. Lives in the encrypted
 * database because the file name and title are medical information. WorkManager only ever
 * sees the [id], never these details.
 */
@Entity(tableName = "pending_uploads")
data class PendingUploadEntity(
    @PrimaryKey val id: String,
    val familyId: String,
    val memberId: String,
    val displayName: String,
    val contentType: String,
    val sizeBytes: Long,
    val sha256: String,
    /** Path of the app-private staged copy, deleted when the upload ends. */
    val stagedPath: String,
    val title: String?,
    val category: String?,
    val allowDuplicate: Boolean,
    /** queued, uploading, failed, duplicate. Finished uploads are deleted. */
    val state: String,
    val documentId: String?,
    val uploadedBytes: Long,
    val errorCode: String?,
    val errorMessage: String?,
    val duplicateOf: String?,
    val createdAt: Long,
)

@Dao
interface PendingUploadDao {
    @Query("SELECT * FROM pending_uploads WHERE familyId = :familyId ORDER BY createdAt DESC")
    fun observe(familyId: String): Flow<List<PendingUploadEntity>>

    @Query("SELECT * FROM pending_uploads WHERE id = :id")
    suspend fun get(id: String): PendingUploadEntity?

    @Query("SELECT * FROM pending_uploads")
    suspend fun all(): List<PendingUploadEntity>

    @Upsert
    suspend fun upsert(upload: PendingUploadEntity)

    @Query("UPDATE pending_uploads SET state = :state, uploadedBytes = :uploadedBytes WHERE id = :id")
    suspend fun progress(id: String, state: String, uploadedBytes: Long)

    @Query("UPDATE pending_uploads SET documentId = :documentId WHERE id = :id")
    suspend fun registered(id: String, documentId: String)

    @Query(
        "UPDATE pending_uploads SET state = :state, errorCode = :code, errorMessage = :message, " +
            "duplicateOf = :duplicateOf WHERE id = :id",
    )
    suspend fun failed(id: String, state: String, code: String?, message: String?, duplicateOf: String?)

    @Query("DELETE FROM pending_uploads WHERE id = :id")
    suspend fun delete(id: String)
}
