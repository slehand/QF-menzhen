package com.ruoyi.web.controller.clinic;

import java.util.Map;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.*;

@RestController
@ConditionalOnProperty(name={"qf.operations.enabled","qf.coordination.enabled"},matchIfMissing=true)
@RequestMapping("/clinic/operations-v4")
public class OperationsController {
    private final OperationsService service;
    public OperationsController(OperationsService service){this.service=service;}
    @GetMapping
    @PreAuthorize("@ss.hasPermi('clinic:coordination')")
    public Object summary(@RequestParam(required=false) String date,@RequestParam(required=false) String stage,
                          @RequestParam(required=false) Long owner,@RequestParam(required=false) String category){
        return service.summary(date,stage,owner,category);
    }
    @GetMapping("/drill")
    @PreAuthorize("@ss.hasPermi('clinic:coordination')")
    public Object drill(@RequestParam(required=false) String date,@RequestParam(required=false) Long department){return service.drill(date,department);}
    @GetMapping("/issues/{id}")
    @PreAuthorize("@ss.hasPermi('clinic:coordination')")
    public Object detail(@PathVariable long id){return service.detail(id);}
    @PostMapping("/actions")
    @PreAuthorize("@ss.hasPermi('clinic:coordination')")
    public Object action(@RequestBody OperationsService.Action input){return service.action(input);}
    @PostMapping("/scan-notices")
    @PreAuthorize("@ss.hasPermi('clinic:coordination')")
    public Object process(){service.runScan();return Map.of("status","SCANNED");}
    @PostMapping("/callback")
    @PreAuthorize("@ss.hasPermi('clinic:audit')")
    public Object callback(@RequestHeader(value="X-Clinic-Bridge",required=false) String credential,
                           @RequestBody OperationsService.Callback input){return service.callback(credential,input);}
    @ExceptionHandler(ClinicService.Failure.class)
    public ResponseEntity<Map<String,String>> fail(ClinicService.Failure e){
        HttpStatus status="NO_PERMISSION".equals(e.code)?HttpStatus.FORBIDDEN:
            ("INVALID_INPUT".equals(e.code)?HttpStatus.BAD_REQUEST:HttpStatus.CONFLICT);
        return ResponseEntity.status(status).body(Map.of("code",e.code,"message",e.getMessage()));
    }
}
