package com.unlimit.api.tests.support

fun <T> retryOnFailure(maxRetries: Int = 2, block: () -> T): T {
    var lastError: Throwable? = null
    for (attempt in 1..maxRetries + 1) {
        try {
            return block()
        } catch (e: Throwable) {
            lastError = e
            if (attempt <= maxRetries) {
                TestLog.info("Attempt $attempt/${maxRetries + 1} failed, retrying: ${e.message}")
            }
        }
    }
    throw lastError!!
}
