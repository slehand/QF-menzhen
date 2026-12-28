package com.ruoyi.web.controller.clinic;

import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import java.time.LocalDate;
import java.util.*;
import static com.ruoyi.web.controller.clinic.CoordinationService.*;

@RestController
@RequestMapping("/clinic/fulfillment")
public class FulfillmentController {
    private final FulfillmentService service;
    private final ArrivalService arrivals;
    private final HandoverService handovers;

    public FulfillmentController(FulfillmentService service,ArrivalService arrivals,HandoverService handovers) {
        this.service=service;
        this.arrivals=arrivals;
        this.handovers=handovers;
    }

    public record Period(LocalDate from,LocalDate to) {}

    @GetMapping("/summary")
    public Object summary(@RequestParam LocalDate from,@RequestParam LocalDate to) {
        return service.report(from,to,false);
    }

    @PostMapping("/snapshots")
    public Object freeze(@RequestBody Period period) { return service.report(period.from(),period.to(),true); }

    @GetMapping("/snapshots")
    public Object history() { return service.history(); }

    @GetMapping("/snapshots/{id}")
    public Object snapshot(@PathVariable String id) { return service.snapshot(id); }

    @GetMapping("/details")
    public Object details(@RequestParam String snapshot_id,@RequestParam String metric) {
        var rows=(List<?>)service.snapshot(snapshot_id).get("details");
        return rows.stream().filter(r->metric.equals(((Map<?,?>)r).get("metric"))).toList();
    }

    // Read-only tool projection. Never pass summaries, staff notes or free-form material fields to the assistant.
    @GetMapping("/context")
    public Object context(@RequestParam String no) {
        var windows=new ArrayList<Map<String,Object>>();
        var sheets=new ArrayList<Map<String,Object>>();
        Set<Long> arrivalIds=new HashSet<>();
        var visible=handovers.list(null,null);
        if (no.startsWith("HO")) {
            for (var h:visible) if (no.equals(h.get("handover_no")))
                for (String id:str(h,"arrival_ids").split(",")) arrivalIds.add(Long.valueOf(id));
        }
        for (var r:arrivals.list(null,null,null,false)) {
            if (!arrivalIds.contains(r.get("id")) && !no.equals(r.get("arrival_no")) && !no.equals(r.get("booking_no"))
                    && !no.equals(r.get("referral_no")) && !no.equals(r.get("appointment_no"))) continue;
            if (r.get("id")!=null) arrivalIds.add(num(r,"id"));
            var w=new LinkedHashMap<String,Object>();
            for (String k:List.of("appointment_no","referral_no","booking_no","arrival_no","campus","status","begins","ends",
                    "exam_begins","gap_minutes","travel_minutes","grace_minutes","source_ok","service_version"))
                w.put(k,r.get(k));
            windows.add(w);
        }
        if (windows.isEmpty()) throw fail("NO_PERMISSION","请核对凭证和当前授权。");
        for (var h:visible) {
            if (no.startsWith("HO") && !no.equals(h.get("handover_no"))) continue;
            if (Arrays.stream(str(h,"arrival_ids").split(",")).noneMatch(s->arrivalIds.contains(Long.valueOf(s)))) continue;
            var data=(Map<?,?>)handovers.detail(num(h,"id"));
            var missing=new ArrayList<String>();
            for (Object item:(List<?>)data.get("items")) {
                var line=(Map<?,?>)item;
                if ("MISSING".equals(line.get("status"))) missing.add(line.get("arrival_no")+" "+line.get("kind"));
            }
            sheets.add(map("no",h.get("handover_no"),"status",data.get("status"),"missing",missing,
                "remaining",data.get("remaining"),"authorized",data.get("authorized"),"overdue",data.get("overdue"),
                "accepted",data.get("accepted"),"due_at",data.get("due_at")));
        }
        return map("windows",windows,"sheets",sheets);
    }

    @ExceptionHandler(ClinicService.Failure.class)
    public ResponseEntity<?> error(ClinicService.Failure e) {
        return ResponseEntity.status(e.code.equals("NO_PERMISSION")?403:400).body(Map.of("code",e.code,"message",e.getMessage()));
    }
}
