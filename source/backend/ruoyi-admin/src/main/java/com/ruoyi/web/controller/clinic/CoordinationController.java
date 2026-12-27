package com.ruoyi.web.controller.clinic;

import java.util.Map;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@ConditionalOnProperty(name="qf.coordination.enabled",matchIfMissing=true)
@RequestMapping("/clinic")
@PreAuthorize("@ss.hasPermi('clinic:coordination')")
public class CoordinationController {
    private final CoordinationService service;

    public CoordinationController(CoordinationService service) { this.service=service; }

    @GetMapping("/coordination")
    public Object dashboard() { return service.dashboard(); }

    @GetMapping("/schedule-changes/{id}/impact")
    public Object impact(@PathVariable long id) { return service.impact(id); }

    @GetMapping("/rebook-cases/{id}")
    public Object caseDetail(@PathVariable long id) { return service.caseDetail(id); }

    @GetMapping("/coordination/results/{requestId}")
    public Object result(@PathVariable String requestId) { return service.result(requestId); }

    @GetMapping("/batch-actions/{id}")
    public Object batchDetail(@PathVariable long id) { return service.batchTimeline(id); }

    @PostMapping("/coordination/actions")
    public Object command(@RequestBody CoordinationService.Command input) { return service.command(input); }

    @PostMapping("/rebook-previews")
    public Object preview(@RequestBody CoordinationService.Command input) {
        return service.command(withAction(input,"preview",null));
    }

    @PostMapping("/rebook-previews/{id}/confirm")
    public Object confirm(@PathVariable String id,@RequestBody CoordinationService.Command input) {
        return service.command(withAction(input,"confirm",id));
    }

    @PostMapping("/batch-actions/{id}/review")
    public Object review(@PathVariable long id,@RequestBody CoordinationService.Command input) {
        return service.command(new CoordinationService.Command("batch-review",id,input.expected_version(),
            input.request_id(),null,input.note(),null,null));
    }

    private CoordinationService.Command withAction(CoordinationService.Command in,String action,String id) {
        return new CoordinationService.Command(action,in.business_id(),in.expected_version(),in.request_id(),
            in.target_id(),in.note(),in.session_id(),id);
    }

    @ExceptionHandler(ClinicService.Failure.class)
    public ResponseEntity<Map<String,String>> failure(ClinicService.Failure e) {
        HttpStatus status=switch(e.code) {
            case "NO_PERMISSION" -> HttpStatus.FORBIDDEN;
            case "NOT_FOUND" -> HttpStatus.NOT_FOUND;
            case "INVALID_INPUT","INVALID_ACTION" -> HttpStatus.BAD_REQUEST;
            default -> HttpStatus.CONFLICT;
        };
        return ResponseEntity.status(status).body(Map.of("code",e.code,"message",e.getMessage()));
    }
}
