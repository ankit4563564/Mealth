package com.mealth.app.core.database

import androidx.room.Dao
import androidx.room.Entity
import androidx.room.PrimaryKey
import androidx.room.Query
import androidx.room.Transaction
import androidx.room.Upsert
import kotlinx.coroutines.flow.Flow

/**
 * The families the user belongs to, cached so the app can show them offline. Contains no
 * medical data; it lives in the encrypted database regardless.
 */
@Entity(tableName = "cached_families")
data class CachedFamilyEntity(
    @PrimaryKey val id: String,
    val name: String,
    val role: String,
    val memberCount: Int,
    val position: Int,
)

@Dao
interface FamilyCacheDao {
    @Query("SELECT * FROM cached_families ORDER BY position")
    fun observe(): Flow<List<CachedFamilyEntity>>

    @Query("SELECT * FROM cached_families ORDER BY position")
    suspend fun all(): List<CachedFamilyEntity>

    @Upsert
    suspend fun upsert(families: List<CachedFamilyEntity>)

    @Query("DELETE FROM cached_families")
    suspend fun clear()

    @Transaction
    suspend fun replaceAll(families: List<CachedFamilyEntity>) {
        clear()
        upsert(families)
    }
}
