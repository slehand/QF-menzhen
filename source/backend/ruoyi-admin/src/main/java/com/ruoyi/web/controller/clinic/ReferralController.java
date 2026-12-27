package com.ruoyi.web.controller.clinic;

import java.util.Map;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/clinic")
public class ReferralController {
    private final ReferralService service;

    private final CampusCatalog catalog;

    public ReferralController(ReferralService service, CampusCatalog catalog) {
        this.service=service;
        this.catalog=catalog;
    }

    @PreAuthorize("@ss.hasPermi('clinic:catalog')")
    @GetMapping("/management/campus-services")
    public Object catalog() { return catalog.list(); }

    @PreAuthorize("@ss.hasPermi('clinic:catalog')")
    @PostMapping("/management/campus-services")
    public Object createService(@RequestBody CampusCatalog.Entry entry) { return catalog.publish(null,entry); }

    @PreAuthorize("@ss.hasPermi('clinic:catalog')")
    @PutMapping("/management/campus-services/{id}")
    public Object changeService(@PathVariable long id,@RequestBody CampusCatalog.Entry entry) {
        return catalog.publish(id,entry);
    }

    @GetMapping("/campuses")
    public Object campuses() { return service.campuses(); }

    @GetMapping("/campus-services")
    public Object services(@RequestParam(required=false) Long campus_id) {
        return service.services(campus_id,null);
    }

    @GetMapping("/campus-services/{id}/windows")
    public Object windows(@PathVariable long id) { return service.services(null,id); }

    @GetMapping("/referrals")
    public Object list(@RequestParam(required=false) Long appointment_id,
                       @RequestParam(required=false) Long campus_id,
                       @RequestParam(required=false) String status,
                       @RequestParam(required=false) String date,@RequestParam(required=false) String owner) {
        return service.query(null,appointment_id,campus_id,status,date,owner);
    }

    @GetMapping("/referrals/{id}")
    public Object detail(@PathVariable long id) { return service.detail(id); }

    @GetMapping("/referral-context/{appointmentId}")
    public Object context(@PathVariable long appointmentId) {
        return service.query(null,appointmentId,null,null,null,null);
    }

    @GetMapping(value="/referrals/export",produces="text/csv;charset=UTF-8")
    public ResponseEntity<String> export(@RequestParam(required=false) Long appointment_id,
                                         @RequestParam(required=false) Long campus_id,
                                         @RequestParam(required=false) String status,
                                         @RequestParam(required=false) String date,@RequestParam(required=false) String owner) {
        var csv=new StringBuilder("referral_no,appointment_id,target_campus_id,service_id,status,version\r\n");
        for (var row:service.query(null,appointment_id,campus_id,status,date,owner)) {
            csv.append("%s,%s,%s,%s,%s,%s\r\n".formatted(row.get("referral_no"),row.get("appointment_id"),
                row.get("target_campus_id"),row.get("service_id"),row.get("status"),row.get("version")));
        }
        return ResponseEntity.ok().header("Content-Disposition","attachment; filename=referrals.csv").body(csv.toString());
    }

    @PostMapping("/referrals/preview")
    public Object preview(@RequestBody ReferralService.Input input) { return service.preview(null,input); }

    @PostMapping("/referrals")
    public Object create(@RequestBody ReferralService.Input input) { return service.execute(0,"create",input); }

    @PostMapping("/referrals/{id}/preview")
    public Object previewAction(@PathVariable long id,@RequestBody ReferralService.Input input) {
        return service.preview(id,input);
    }

    @PostMapping("/referrals/{id}/{action:confirm|accept|reject|withdraw}")
    public Object action(@PathVariable long id,@PathVariable String action,@RequestBody ReferralService.Input input) {
        return service.execute(id,action,input);
    }

    @ExceptionHandler(ClinicService.Failure.class)
    public ResponseEntity<Map<String,String>> failure(ClinicService.Failure e) {
        var status=switch(e.code) {
            case "NO_PERMISSION","CAMPUS_ACCESS_DENIED" -> HttpStatus.FORBIDDEN;
            case "NOT_FOUND" -> HttpStatus.NOT_FOUND;
            case "INVALID_INPUT" -> HttpStatus.BAD_REQUEST;
            default -> HttpStatus.CONFLICT;
        };
        return ResponseEntity.status(status).body(Map.of("code",e.code,"message",e.getMessage()));
    }
}
