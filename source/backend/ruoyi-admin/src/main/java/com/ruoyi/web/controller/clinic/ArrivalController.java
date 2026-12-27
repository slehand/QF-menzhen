package com.ruoyi.web.controller.clinic;

import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

import java.util.Map;

@RestController
@RequestMapping("/clinic")
public class ArrivalController {
    private final ArrivalService service;
    public ArrivalController(ArrivalService service) { this.service=service; }

    @GetMapping("/arrival-windows")
    public Object windows(@RequestParam long booking_id) { return service.windows(booking_id); }

    @PostMapping("/arrival-windows")
    public Object open(@RequestBody ArrivalService.Window input) { return service.open(input); }

    @GetMapping("/arrivals/results/{requestId}")
    public Object result(@PathVariable String requestId) { return service.result(requestId); }
    @GetMapping("/arrivals")
    public Object list(@RequestParam(required=false) Long appointment_id) {
        return service.list(appointment_id,null,null,false);
    }

    @GetMapping("/arrival-context/{appointmentId}")
    public Object context(@PathVariable long appointmentId) { return list(appointmentId); }

    @GetMapping("/arrivals/{id:[0-9]+}")
    public Object detail(@PathVariable long id) { return service.detail(id); }

    @PostMapping({"/arrivals/preview","/arrivals/{id}/preview"})
    public Object preview(@PathVariable(required=false) Long id,@RequestBody ArrivalService.Input input) {
        return service.preview(id,input);
    }

    @PostMapping("/arrivals")
    public Object assign(@RequestBody ArrivalService.Input input) { return service.command(null,"assign",input); }

    @PostMapping("/arrivals/{id}/{action:check-in|no-show|request-change|reschedule}")
    public Object handle(@PathVariable long id,@PathVariable String action,@RequestBody ArrivalService.Input input) {
        return service.command(id,action,input);
    }

    @GetMapping(value="/arrivals/export",produces="text/csv;charset=UTF-8")
    public String export(@RequestParam(required=false) Long appointment_id) {
        var csv=new StringBuilder("appointment_id,referral_no,booking_no,arrival_no,status,begins,ends\r\n");
        for (var r:service.list(appointment_id,null,null,false)) {
            for (String k:new String[]{"appointment_id","referral_no","booking_no","arrival_no","status","begins"})
                csv.append(r.get(k)==null?"":r.get(k)).append(',');
            csv.append(r.get("ends")==null?"":r.get("ends")).append("\r\n");
        }
        return csv.toString();
    }

    @ExceptionHandler(DuplicateKeyException.class)
    public ResponseEntity<?> duplicate() {
        return ResponseEntity.status(409).body(Map.of("code","DUPLICATE","message","窗口或分配已存在，请刷新核对。"));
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
