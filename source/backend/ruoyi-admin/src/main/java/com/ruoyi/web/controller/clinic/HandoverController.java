package com.ruoyi.web.controller.clinic;

import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import java.util.Map;

@RestController
@RequestMapping("/clinic")
public class HandoverController {
    private final HandoverService service;
    public HandoverController(HandoverService service) { this.service=service; }

    @GetMapping("/handovers/candidates")
    public Object candidates(@RequestParam(required=false) Long appointment_id) {
        return service.candidates(appointment_id);
    }

    @GetMapping("/handovers")
    public Object list(@RequestParam(required=false) Long appointment_id) {
        return service.list(appointment_id,null);
    }

    @GetMapping("/handovers/{id:[0-9]+}")
    public Object detail(@PathVariable long id) { return service.detail(id); }

    @GetMapping("/handovers/results/{requestId}")
    public Object result(@PathVariable String requestId) { return service.result(requestId); }

    @GetMapping("/handover-context/{appointmentId}")
    public Object context(@PathVariable long appointmentId) { return list(appointmentId); }

    @GetMapping(value="/handovers/export",produces="text/csv;charset=UTF-8")
    public String export(@RequestParam(required=false) Long appointment_id) {
        var csv=new StringBuilder("handover_no,campus_id,status,total,completed,remaining\r\n");
        for (var h:service.list(appointment_id,null))
            csv.append("%s,%s,%s,%s,%s,%s\r\n".formatted(h.get("handover_no"),h.get("campus_id"),h.get("status"),
                h.get("total"),h.get("completed"),h.get("remaining")));
        return csv.toString();
    }

    @PostMapping({"/handovers/preview","/handovers/{id}/preview"})
    public Object preview(@PathVariable(required=false) Long id,@RequestBody HandoverService.Input i) {
        return service.preview(id,i);
    }

    @PostMapping("/handovers")
    public Object create(@RequestBody HandoverService.Input i) { return service.command(null,"create",i); }

    @PostMapping("/handovers/{id}/{action:authorize|revoke|notify|supplement|accept|confirm|reject}")
    public Object command(@PathVariable long id,@PathVariable String action,@RequestBody HandoverService.Input i) {
        return service.command(id,action,i);
    }

    @ExceptionHandler(DuplicateKeyException.class)
    public ResponseEntity<?> duplicate() {
        return ResponseEntity.status(409).body(Map.of("code","DUPLICATE","message","来源已办理，请刷新清单。"));
    }

    @ExceptionHandler(ClinicService.Failure.class)
    public ResponseEntity<?> error(ClinicService.Failure e) {
        int status=switch(e.code) {
            case "NO_PERMISSION" -> 403;
            case "INVALID_INPUT" -> 400;
            case "NOT_FOUND" -> 404;
            default -> 409;
        };
        return ResponseEntity.status(status).body(Map.of("code",e.code,"message",e.getMessage()));
    }
}
