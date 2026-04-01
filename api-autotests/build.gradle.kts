import org.jetbrains.kotlin.gradle.tasks.KotlinCompile
import org.openapitools.generator.gradle.plugin.tasks.GenerateTask
import java.net.URI

plugins {
    kotlin("jvm") version "2.1.20"
    id("org.openapi.generator") version "7.6.0"
    id("io.qameta.allure") version "2.12.0"
}

group = "com.unlimit"
version = "1.0.0"

repositories {
    mavenCentral()
}

java {
    toolchain {
        languageVersion = JavaLanguageVersion.of(21)
    }
}

kotlin {
    jvmToolchain(21)
}

val openApiSpecUrl = providers
    .gradleProperty("openApiSpecUrl")
    .orElse("http://localhost:3000/openapi.json")

val generatedDir = layout.buildDirectory.dir("generated/openapi")
val openApiSpecFile = layout.buildDirectory.file("openapi/spec.json")

dependencies {
    testImplementation("io.rest-assured:rest-assured:5.5.0")
    testImplementation("com.fasterxml.jackson.module:jackson-module-kotlin:2.18.2")
    testImplementation("org.assertj:assertj-core:3.27.3")
    testImplementation(kotlin("test"))
    testImplementation("org.junit.jupiter:junit-jupiter-params")
    testImplementation("io.qameta.allure:allure-junit5:2.29.1")
}

tasks.withType<Test>().configureEach {
    useJUnitPlatform {
        val includeTags = System.getProperty("includeTags")
        val excludeTags = System.getProperty("excludeTags")
        if (includeTags != null) includeTags(includeTags)
        if (excludeTags != null) excludeTags(excludeTags)
    }
    systemProperty("allure.results.directory", "$projectDir/build/allure-results")
    System.getProperty("base.url")?.let { systemProperty("base.url", it) }
}

allure {
    adapter {
        frameworks {
            junit5 {
                adapterVersion.set("2.29.1")
            }
        }
    }
}

val fetchOpenApiSpec by tasks.registering {
    group = "openapi"
    description = "Downloads OpenAPI spec to build/openapi/spec.json"
    outputs.file(openApiSpecFile)

    doLast {
        val specFile = openApiSpecFile.get().asFile
        specFile.parentFile.mkdirs()
        val primaryUrl = openApiSpecUrl.get()
        val fallbackUrls = listOf(
            primaryUrl,
            "http://localhost:3000/openapi.json",
            "http://localhost:3000/swagger-json",
            "http://localhost:3000/docs-json",
            "http://localhost:3000/v3/api-docs"
        ).distinct()

        var success = false
        var lastError: Exception? = null

        for (url in fallbackUrls) {
            try {
                URI.create(url).toURL().openStream().use { input ->
                    specFile.outputStream().use { output ->
                        input.copyTo(output)
                    }
                }
                logger.lifecycle("OpenAPI spec downloaded from $url to ${specFile.absolutePath}")
                success = true
                break
            } catch (e: Exception) {
                lastError = e
            }
        }

        if (!success) {
            throw GradleException(
                "Cannot download OpenAPI spec. Checked URLs: $fallbackUrls. " +
                    "Start API service and/or pass -PopenApiSpecUrl=<your-swagger-json-url>.",
                lastError
            )
        }
    }
}

val openApiGenerate by tasks.existing(GenerateTask::class) {
    dependsOn(fetchOpenApiSpec)

    generatorName.set("kotlin")
    inputSpec.set(openApiSpecFile.map { it.asFile.absolutePath })
    outputDir.set(generatedDir.get().asFile.absolutePath)

    modelPackage.set("com.unlimit.api.generated.dto")
    packageName.set("com.unlimit.api.generated")

    generateApiTests.set(false)
    generateModelTests.set(false)
    generateApiDocumentation.set(false)
    generateModelDocumentation.set(false)

    configOptions.set(
        mapOf(
            "serializationLibrary" to "jackson",
            "dateLibrary" to "java8",
            "sourceFolder" to "src/main/kotlin",
            "enumPropertyNaming" to "UPPERCASE"
        )
    )

    globalProperties.set(
        mapOf(
            "models" to ""
        )
    )
}

tasks.withType<KotlinCompile>().configureEach {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_21)
    }
}

tasks.register("regenerateApiArtifacts") {
    group = "openapi"
    description = "Regenerates DTO from openApiSpecUrl"
    dependsOn(openApiGenerate)
}

tasks.named("clean") {
    doLast {
        delete(generatedDir)
    }
}
