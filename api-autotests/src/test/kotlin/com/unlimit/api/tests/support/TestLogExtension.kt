package com.unlimit.api.tests.support

import io.qameta.allure.Allure
import org.junit.jupiter.api.extension.AfterEachCallback
import org.junit.jupiter.api.extension.BeforeEachCallback
import org.junit.jupiter.api.extension.ExtensionContext
import java.time.OffsetDateTime
import java.time.format.DateTimeFormatter

object TestLog {
    private val buffer = ThreadLocal.withInitial { StringBuilder() }

    fun info(message: String) {
        val timestamp = OffsetDateTime.now().format(DateTimeFormatter.ISO_OFFSET_DATE_TIME)
        buffer.get().append("[").append(timestamp).append("] ").append(message).append("\n")
    }

    fun read(): String = buffer.get().toString()

    fun clear() {
        buffer.get().setLength(0)
    }
}

class TestLogExtension : BeforeEachCallback, AfterEachCallback {
    override fun beforeEach(context: ExtensionContext) {
        TestLog.clear()
        TestLog.info("Start test: ${context.displayName}")
    }

    override fun afterEach(context: ExtensionContext) {
        TestLog.info("Finish test: ${context.displayName}")
        Allure.addAttachment("test-log.txt", "text/plain", TestLog.read(), ".txt")
        TestLog.clear()
    }
}
