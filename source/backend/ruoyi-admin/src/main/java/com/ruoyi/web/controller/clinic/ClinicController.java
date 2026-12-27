package com.ruoyi.web.controller.clinic;

import com.ruoyi.common.annotation.Log;
import com.ruoyi.common.enums.BusinessType;
import com.ruoyi.common.utils.SecurityUtils;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.servlet.mvc.method.annotation.StreamingResponseBody;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;

import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.Duration;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/clinic")
public class ClinicController {
    private final ClinicService service;
    private final ReferralDraftService drafts;
    private final ObjectMapper json;
    private final String aiUrl;
    private final String bridgeSecret;
    private final HttpClient client = HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1)
        .connectTimeout(Duration.ofSeconds(4)).build();

    public record Preview(String sessionId, String action, long target) {}
    public record Confirmation(String sessionId, String confirmation) {}
    public record Session(String sessionId) {}

    public ClinicController(ClinicService service, ObjectMapper json, ReferralDraftService drafts,
            @Value("${qf.ai-url:http://127.0.0.1:38081}") String aiUrl,
            @Value("${qf.bridge-secret:}") String bridgeSecret) {
        this.service = service;
        this.drafts = drafts;
        this.json = json;
        this.aiUrl = aiUrl;
        this.bridgeSecret = bridgeSecret;
    }

    @PostMapping("/exam-intakes")
    @PreAuthorize("@ss.hasRole('qf_desk')")
    public Object intake(@RequestBody ReferralDraftService.Paper paper) { return drafts.intake(paper); }

    @PostMapping("/referral-drafts/validate")
    @PreAuthorize("@ss.hasPermi('clinic:chat')")
    public Object evidence(@RequestHeader(value="X-Clinic-Bridge",defaultValue="") String secret,
                           @RequestBody ReferralDraftService.Input input) {
        verifyBridge(secret);
        return drafts.validate(input);
    }

    @PostMapping("/referral-drafts")
    @PreAuthorize("@ss.hasPermi('clinic:chat')")
    public Object draft(@RequestHeader(value="X-Clinic-Bridge",defaultValue="") String secret,
                        @RequestBody ReferralDraftService.Input input) {
        verifyBridge(secret);
        return drafts.save(input);
    }

    @GetMapping("/referral-drafts/{no}")
    @PreAuthorize("@ss.hasPermi('clinic:chat')")
    public Object draft(@PathVariable String no) { return drafts.detail(no); }

    @GetMapping("/schedules")
    @PreAuthorize("@ss.hasPermi('clinic:chat')")
    public List<Map<String,Object>> schedules(@RequestParam(required=false) String department,
            @RequestParam(required=false) LocalDate date) {
        return service.schedules(department, date, null, false);
    }

    @GetMapping("/appointments/me")
    @PreAuthorize("@ss.hasRole('qf_patient')")
    public List<Map<String,Object>> mine() { return service.mine(SecurityUtils.getUserId()); }

    @GetMapping("/batches/expiring")
    @PreAuthorize("@ss.hasAnyRoles('qf_desk,admin')")
    public List<Map<String,Object>> expiring() { return service.batches(true); }

    @PostMapping("/appointments/preview")
    @PreAuthorize("@ss.hasRole('qf_patient')")
    public Map<String,Object> preview(@RequestHeader("X-Clinic-Bridge") String secret, @RequestBody Preview input) {
        verifyBridge(secret);
        return service.preview(SecurityUtils.getUserId(), checkSession(input.sessionId()), input.action(), input.target());
    }

    @PostMapping("/appointments/confirm")
    @PreAuthorize("@ss.hasRole('qf_patient')")
    public Map<String,Object> confirm(@RequestHeader("X-Clinic-Bridge") String secret, @RequestBody Confirmation input) {
        verifyBridge(secret);
        if (input.confirmation() == null || !input.confirmation().matches("[a-f0-9]{32}"))
            throw new ClinicService.Failure("CONFIRMATION_INVALID", "确认凭证格式无效。");
        return service.confirm(SecurityUtils.getUserId(), checkSession(input.sessionId()), input.confirmation());
    }

    @PostMapping("/appointments/void")
    @PreAuthorize("@ss.hasRole('qf_patient')")
    public Map<String,Object> discard(@RequestHeader("X-Clinic-Bridge") String secret, @RequestBody Session input) {
        verifyBridge(secret);
        service.voidPreview(SecurityUtils.getUserId(), checkSession(input.sessionId()));
        return Map.of("state","VOID");
    }

    @GetMapping("/management/schedules")
    @PreAuthorize("@ss.hasAnyRoles('qf_desk,qf_doctor,admin')")
    public List<Map<String,Object>> manageSchedules() { return service.schedules(null, null, doctorAccount(), true); }

    @GetMapping("/management/appointments")
    @PreAuthorize("@ss.hasAnyRoles('qf_desk,qf_doctor,admin')")
    public List<Map<String,Object>> manageAppointments() { return service.managedAppointments(doctorAccount()); }

    @GetMapping("/management/doctors")
    @PreAuthorize("@ss.hasAnyRoles('qf_desk,qf_doctor,admin')")
    public List<Map<String,Object>> doctors() { return service.doctors(doctorAccount()); }

    @PostMapping("/management/schedules")
    @PreAuthorize("@ss.hasAnyRoles('qf_desk,admin')")
    @Log(title = "医生排班", businessType = BusinessType.INSERT, isSaveRequestData = false, isSaveResponseData = false)
    public void addSchedule(@RequestBody ClinicService.ScheduleInput input) { service.saveSchedule(null, input); }

    @PutMapping("/management/schedules/{id}")
    @PreAuthorize("@ss.hasAnyRoles('qf_desk,admin')")
    @Log(title = "医生排班", businessType = BusinessType.UPDATE, isSaveRequestData = false, isSaveResponseData = false)
    public void editSchedule(@PathVariable long id, @RequestBody ClinicService.ScheduleInput input) {
        service.saveSchedule(id, input);
    }

    @DeleteMapping("/management/schedules/{id}")
    @PreAuthorize("@ss.hasAnyRoles('qf_desk,admin')")
    @Log(title = "医生排班", businessType = BusinessType.DELETE, isSaveRequestData = false, isSaveResponseData = false)
    public void deactivateSchedule(@PathVariable long id) { service.deactivateSchedule(id); }

    @GetMapping("/management/batches")
    @PreAuthorize("@ss.hasAnyRoles('qf_desk,admin')")
    public List<Map<String,Object>> batches() { return service.batches(false); }

    @GetMapping("/management/medicines")
    @PreAuthorize("@ss.hasAnyRoles('qf_desk,admin')")
    public List<Map<String,Object>> medicines() { return service.medicines(); }

    @PostMapping("/management/batches")
    @PreAuthorize("@ss.hasAnyRoles('qf_desk,admin')")
    @Log(title = "药品批次", businessType = BusinessType.INSERT, isSaveRequestData = false, isSaveResponseData = false)
    public void addBatch(@RequestBody ClinicService.BatchInput input) { service.saveBatch(null, input); }

    @PutMapping("/management/batches/{id}")
    @PreAuthorize("@ss.hasAnyRoles('qf_desk,admin')")
    @Log(title = "药品批次", businessType = BusinessType.UPDATE, isSaveRequestData = false, isSaveResponseData = false)
    public void editBatch(@PathVariable long id, @RequestBody ClinicService.BatchInput input) { service.saveBatch(id, input); }

    @DeleteMapping("/management/batches/{id}")
    @PreAuthorize("@ss.hasAnyRoles('qf_desk,admin')")
    @Log(title = "药品批次", businessType = BusinessType.DELETE, isSaveRequestData = false, isSaveResponseData = false)
    public void deleteBatch(@PathVariable long id) { service.deleteBatch(id); }

    @PostMapping(value="/chat", produces=MediaType.TEXT_EVENT_STREAM_VALUE)
    @PreAuthorize("@ss.hasPermi('clinic:chat')")
    public ResponseEntity<StreamingResponseBody> chat(@RequestBody JsonNode input, HttpServletRequest request)
            throws IOException {
        if (input == null || !input.isObject() || json.writeValueAsBytes(input).length > 8192)
            throw new ClinicService.Failure("INVALID_INPUT", "请求格式不正确或内容过长。");
        var downstream = agentRequest("/chat", request)
            .header(HttpHeaders.CONTENT_TYPE, MediaType.APPLICATION_JSON_VALUE)
            .POST(HttpRequest.BodyPublishers.ofByteArray(json.writeValueAsBytes(input))).build();
        StreamingResponseBody stream = output -> {
            HttpResponse<java.io.InputStream> response;
            try {
                response = client.send(downstream, HttpResponse.BodyHandlers.ofInputStream());
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                return;
            } catch (IOException e) {
                output.write(failedStream().getBytes(StandardCharsets.UTF_8));
                output.flush();
                return;
            }
            try (var source = response.body()) {
                if (response.statusCode() != 200) {
                    output.write(failedStream().getBytes(StandardCharsets.UTF_8));
                    output.flush();
                    return;
                }
                byte[] buffer = new byte[4096];
                int count;
                while ((count = source.read(buffer)) != -1) {
                    output.write(buffer, 0, count);
                    output.flush();
                }
            }
        };
        return ResponseEntity.ok().contentType(MediaType.TEXT_EVENT_STREAM)
            .header(HttpHeaders.CACHE_CONTROL,"no-store").header("X-Accel-Buffering","no").body(stream);
    }

    @GetMapping("/sessions/{id}")
    @PreAuthorize("@ss.hasPermi('clinic:chat')")
    public ResponseEntity<String> history(@PathVariable String id, HttpServletRequest request)
            throws IOException, InterruptedException {
        return readAgent("/sessions/" + checkSession(id), request);
    }

    @GetMapping("/audit")
    @PreAuthorize("@ss.hasPermi('clinic:audit')")
    public ResponseEntity<String> audit(HttpServletRequest request) throws IOException, InterruptedException {
        return readAgent("/audit", request);
    }

    private ResponseEntity<String> readAgent(String path, HttpServletRequest request)
            throws IOException, InterruptedException {
        var response = client.send(agentRequest(path, request).GET().build(), HttpResponse.BodyHandlers.ofString());
        return ResponseEntity.status(response.statusCode()).contentType(MediaType.APPLICATION_JSON).body(response.body());
    }

    private HttpRequest.Builder agentRequest(String path, HttpServletRequest request) {
        long user = SecurityUtils.getUserId();
        String roles = SecurityUtils.isAdmin() ? "admin" : String.join(",", SecurityUtils.getLoginUser()
            .getUser().getRoles().stream().filter(r -> "0".equals(r.getStatus())).map(r -> r.getRoleKey()).toList());
        if (bridgeSecret.length() < 32) throw new ClinicService.Failure("AI_UNCONFIGURED", "Agent 联调密钥未配置。");
        return HttpRequest.newBuilder(URI.create(aiUrl + path)).timeout(Duration.ofSeconds(38))
            .header("X-Clinic-Bridge",bridgeSecret).header("X-Clinic-User",String.valueOf(user))
            .header("X-Clinic-Roles",roles).header(HttpHeaders.AUTHORIZATION,request.getHeader(HttpHeaders.AUTHORIZATION));
    }

    private void verifyBridge(String supplied) {
        if (bridgeSecret.length() < 32 || !MessageDigest.isEqual(bridgeSecret.getBytes(StandardCharsets.UTF_8),
                supplied.getBytes(StandardCharsets.UTF_8)))
            throw new ClinicService.Failure("BRIDGE_DENIED", "需要通过门诊助手办理。");
    }

    private Long doctorAccount() {
        return SecurityUtils.hasRole("qf_doctor") && !SecurityUtils.isAdmin() && !SecurityUtils.hasRole("qf_desk")
            ? SecurityUtils.getUserId() : null;
    }

    private static String checkSession(String value) {
        if (value == null || !value.matches("[A-Za-z0-9_-]{8,64}"))
            throw new ClinicService.Failure("INVALID_SESSION", "会话编号格式不正确。");
        return value;
    }

    private static String failedStream() {
        return "event: error\ndata: {\"code\":\"AI_UNAVAILABLE\",\"text\":\"门诊助手暂不可用，请稍后重试。\"}\n\nevent: done\ndata: {}\n\n";
    }

    @ExceptionHandler(ClinicService.Failure.class)
    public ResponseEntity<Map<String,String>> failure(ClinicService.Failure e) {
        HttpStatus status = ("BRIDGE_DENIED".equals(e.code) || "NO_PERMISSION".equals(e.code)) ? HttpStatus.FORBIDDEN
            : "AI_UNCONFIGURED".equals(e.code) ? HttpStatus.SERVICE_UNAVAILABLE : HttpStatus.CONFLICT;
        return ResponseEntity.status(status).body(Map.of("code",e.code,"message",e.getMessage()));
    }

    @ExceptionHandler(DataIntegrityViolationException.class)
    public ResponseEntity<Map<String,String>> conflict() {
        return ResponseEntity.status(HttpStatus.CONFLICT).body(Map.of("code","DATA_CONFLICT","message","记录重复或关联数据无效。"));
    }
}
