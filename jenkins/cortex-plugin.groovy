def call(Map config = [:]) {
    echo "[Cortex] Monitoring step for failures..."

    try {
        // Execute the actual pipeline step
        if (config.step) {
            config.step()
        }
    } catch (Exception e) {
        if (config.autoHeal) {
            echo "[Cortex] Failure detected! Reporting build context to Cortex..."
            def webhookUrl = config.webhook ?: "${env.CORTEX_URL ?: 'http://cortex-api.cortex-system.svc.cluster.local:5000'}/webhooks/jenkins"
            def runId = config.runId ?: (env.CORTEX_RUN_ID ?: "${env.JOB_NAME}-${env.BUILD_NUMBER}".replaceAll(/[^A-Za-z0-9_-]/, '-').take(40))
            def token = config.token ?: (env.JENKINS_WEBHOOK_SECRET ?: '')
            def logLines = []
            try {
                logLines = currentBuild.rawBuild.getLog(100)
            } catch (Exception _ignore) {
                echo "[Cortex] Warning: could not read raw build log."
            }
            def consoleLog = logLines.join('\n').take(4000)

            def payload = groovy.json.JsonOutput.toJson([
                run_id      : runId,
                job_name    : env.JOB_NAME ?: 'unknown',
                build_number: (env.BUILD_NUMBER ?: '0') as Integer,
                result      : 'FAILURE',
                duration_ms : currentBuild.duration ?: 0,
                console_log : consoleLog,
            ])

            try {
                def conn = new URL(webhookUrl).openConnection()
                conn.requestMethod = 'POST'
                conn.doOutput = true
                conn.connectTimeout = 5000
                conn.readTimeout = 10000
                conn.setRequestProperty('Content-Type', 'application/json')
                if (token) {
                    conn.setRequestProperty('Authorization', "Bearer ${token}")
                }
                conn.outputStream.withWriter('UTF-8') { it.write(payload) }
                echo "[Cortex] Webhook responded HTTP ${conn.responseCode}"
            } catch (Exception notifyErr) {
                echo "[Cortex] Failed to notify webhook ${webhookUrl}: ${notifyErr.message}"
            }
        }
        throw e
    }
}
