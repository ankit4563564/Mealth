package com.mealth.app.feature.vault

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.pdf.PdfRenderer
import android.os.Build
import android.os.ParcelFileDescriptor
import java.io.Closeable
import java.io.File
import java.util.UUID

/**
 * Renders a document held in memory for on-screen preview.
 *
 * Images are decoded straight from memory. PDFs need a file descriptor, so the bytes are
 * written to an app-private cache file that is deleted as soon as it is opened (the open
 * descriptor keeps working); nothing is left on disk once the preview is closed.
 */
sealed interface PreviewDocument : Closeable {
    val pageCount: Int

    fun render(page: Int, targetWidth: Int): Bitmap?

    class Image(private val bitmap: Bitmap) : PreviewDocument {
        override val pageCount = 1

        override fun render(page: Int, targetWidth: Int): Bitmap = bitmap

        override fun close() = Unit
    }

    class Pdf(private val renderer: PdfRenderer, private val descriptor: ParcelFileDescriptor) : PreviewDocument {
        override val pageCount: Int get() = renderer.pageCount

        @Synchronized
        override fun render(page: Int, targetWidth: Int): Bitmap? {
            if (page !in 0 until renderer.pageCount) return null
            renderer.openPage(page).use { pdfPage ->
                val scale = targetWidth.toFloat() / pdfPage.width
                val height = (pdfPage.height * scale).toInt().coerceIn(1, MAX_SIDE)
                val bitmap = Bitmap.createBitmap(targetWidth, height, Bitmap.Config.ARGB_8888)
                bitmap.eraseColor(Color.WHITE)
                pdfPage.render(bitmap, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
                return bitmap
            }
        }

        @Synchronized
        override fun close() {
            renderer.close()
            descriptor.close()
        }
    }

    companion object {
        private const val MAX_SIDE = 8192

        /** Returns null when this device cannot preview the type (e.g. HEIC before Android 9). */
        fun open(bytes: ByteArray, contentType: String, cacheDir: File, maxImageSide: Int = 2048): PreviewDocument? =
            when (contentType) {
                "application/pdf" -> openPdf(bytes, cacheDir)
                "image/heic", "image/heif" ->
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) decodeImage(bytes, maxImageSide) else null
                else -> decodeImage(bytes, maxImageSide)
            }

        private fun decodeImage(bytes: ByteArray, maxSide: Int): PreviewDocument? {
            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
            if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null
            var sample = 1
            while (maxOf(bounds.outWidth, bounds.outHeight) / (sample * 2) >= maxSide) sample *= 2
            val bitmap = BitmapFactory.decodeByteArray(
                bytes,
                0,
                bytes.size,
                BitmapFactory.Options().apply {
                    inSampleSize =
                        sample
                },
            )
            return bitmap?.let { Image(it) }
        }

        private fun openPdf(bytes: ByteArray, cacheDir: File): PreviewDocument? {
            val dir = File(cacheDir, "vault-preview").apply { mkdirs() }
            val file = File(dir, UUID.randomUUID().toString())
            return try {
                file.writeBytes(bytes)
                val descriptor = ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY)
                file.delete()
                try {
                    Pdf(PdfRenderer(descriptor), descriptor)
                } catch (exception: java.io.IOException) {
                    descriptor.close()
                    null
                } catch (exception: SecurityException) {
                    // Password-protected PDF.
                    descriptor.close()
                    null
                }
            } finally {
                file.delete()
            }
        }

        /** Removes previews left behind if the app was killed mid-open. */
        fun clearCache(cacheDir: File) {
            File(cacheDir, "vault-preview").deleteRecursively()
        }
    }
}
