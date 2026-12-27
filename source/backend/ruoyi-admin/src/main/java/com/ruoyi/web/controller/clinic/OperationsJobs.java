package com.ruoyi.web.controller.clinic;

import java.util.List;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.scheduling.annotation.Scheduled;

@Configuration
@EnableScheduling
@ConditionalOnProperty(name={"qf.operations.enabled","qf.coordination.enabled"},matchIfMissing=true)
public class OperationsJobs {
    private final OperationsService service;
    public OperationsJobs(OperationsService service) { this.service=service; }

    @Scheduled(fixedDelayString="${qf.operations.interval-ms:15000}", initialDelay=7000)
    public void poll() { service.scan(30); }
}
