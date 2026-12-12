package com.mealth.app.core.database

import androidx.room.Dao
import androidx.room.Entity
import androidx.room.PrimaryKey
import androidx.room.Query
import androidx.room.Upsert

/**
 * Offline-first sync bookkeeping: for each synced resource (e.g. "family_members"),
 * the server cursor of the last successful sync. Used by WorkManager sync jobs.
 */
@Entity(tableName = "sync_cursors")
data class SyncCursorEntity(@PrimaryKey val resource: String, val cursor: String?, val lastSyncedAtEpochMillis: Long)

@Dao
interface SyncCursorDao {
    @Query("SELECT * FROM sync_cursors WHERE resource = :resource")
    suspend fun get(resource: String): SyncCursorEntity?

    @Upsert
    suspend fun upsert(cursor: SyncCursorEntity)

    @Query("DELETE FROM sync_cursors")
    suspend fun clear()
}
