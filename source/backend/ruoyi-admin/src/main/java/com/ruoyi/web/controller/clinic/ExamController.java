package com.ruoyi.web.controller.clinic;

import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.ResponseEntity;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.*;

import java.util.Map;

@RestController
@RequestMapping("/clinic")
public class ExamController {
    private final ExamService exams;
    private final ExamResources resources;
    public ExamController(ExamService exams,ExamResources resources) {
        this.exams=exams;
        this.resources=resources;
    }

    @PreAuthorize("@ss.hasPermi('clinic:catalog')")
    @GetMapping("/exam-resources")
    public Object resources() { return resources.resources(); }

    @PreAuthorize("@ss.hasPermi('clinic:catalog')")
    @GetMapping("/resource-slots")
    public Object slots() { return resources.slots(null); }

    @PreAuthorize("@ss.hasPermi('clinic:catalog')")
    @PostMapping("/{type:exam-resources|resource-slots}")
    public Object add(@PathVariable String type,@RequestBody ExamResources.Entry i) {
        return resources.save(type.equals("resource-slots"),null,i);
    }

    @PreAuthorize("@ss.hasPermi('clinic:catalog')")
    @PutMapping("/{type:exam-resources|resource-slots}/{id}")
    public Object toggle(@PathVariable String type,@PathVariable long id,@RequestBody ExamResources.Entry i) {
        return resources.save(type.equals("resource-slots"),id,i);
    }

    @PostMapping("/exam-requests")
    public Object register(@RequestBody ExamService.Input i) { return exams.command("register",0,i); }

    @PostMapping("/exam-requests/{id}/share")
    public Object share(@PathVariable long id,@RequestBody ExamService.Input i) { return exams.command("share",id,i); }

    @GetMapping("/exam-requests/{id}/slots")
    public Object options(@PathVariable long id) { return exams.options(id); }

    @PostMapping("/exam-bookings/preview")
    public Object preview(@RequestBody ExamService.Input i) { return exams.preview(i); }

    @PostMapping("/exam-bookings/hold")
    public Object hold(@RequestBody ExamService.Input i) { return exams.command("hold",0,i); }

    @PostMapping("/exam-bookings/{id}/{action:confirm|release}")
    public Object finish(@PathVariable long id,@PathVariable String action,@RequestBody ExamService.Input i) {
        return exams.command(action,id,i);
    }

    @GetMapping("/{type:exam-requests|exam-bookings}")
    public Object list(@PathVariable String type,@RequestParam(required=false) Long appointment_id) {
        return exams.list(type.equals("exam-bookings"),null,appointment_id);
    }

    @GetMapping("/{type:exam-requests|exam-bookings}/{id:[0-9]+}")
    public Object detail(@PathVariable String type,@PathVariable long id) {
        return exams.detail(type.equals("exam-bookings"),id);
    }

    @GetMapping("/exam-context/{appointmentId}")
    public Object context(@PathVariable long appointmentId) {
        return exams.list(false,null,appointmentId);
    }

    @GetMapping(value="/{type:exam-requests|exam-bookings}/export",produces="text/csv;charset=UTF-8")
    public ResponseEntity<String> export(@PathVariable String type,@RequestParam(required=false) Long appointment_id) {
        var csv=new StringBuilder("request_no,appointment_id,campus_id,booking_no,begins,ends,status\r\n");
        for (var r:exams.list(type.equals("exam-bookings"),null,appointment_id)) {
            csv.append("%s,%s,%s,%s,%s,%s,%s\r\n".formatted(r.get("request_no"),r.get("appointment_id"),
                r.get("target_campus_id"),empty(r.get("booking_no")),empty(r.get("begins")),empty(r.get("ends")),r.get("status")));
        }
        return ResponseEntity.ok().header("Content-Disposition","attachment; filename="+type+".csv").body(csv.toString());
    }

    private String empty(Object value) { return value==null?"":value.toString(); }

    @ExceptionHandler(DuplicateKeyException.class)
    public ResponseEntity<?> duplicate() {
        return ResponseEntity.status(409).body(Map.of("code","DUPLICATE","message","编号、资源或预约已存在，请刷新核对。"));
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
