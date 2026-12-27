package com.ruoyi.web.controller.clinic;

import com.ruoyi.common.utils.SecurityUtils;
import org.springframework.stereotype.Component;

import static com.ruoyi.web.controller.clinic.CoordinationService.fail;

/** Shared SQL predicate for queries joining qf_referral_request as r. */
@Component
public class ReferralAccess {
    boolean role(String name) {
        return SecurityUtils.getLoginUser().getUser().getRoles().stream()
            .anyMatch(r -> name.equals(r.getRoleKey()) && "0".equals(r.getStatus()));
    }

    void requireRole(String name) {
        if (!role(name)) throw fail("NO_PERMISSION","当前岗位不能执行此操作。");
    }

    // No caller-supplied user, campus or role. Authorization is specific to a single referral.
    String scope() {
        long user = SecurityUtils.getUserId();
        if (role("qf_patient")) return "r.patient_id=" + user;
        if (role("qf_desk")) return """
            EXISTS (SELECT 1 FROM qf_campus_staff f WHERE f.campus_id=r.source_campus_id
              AND f.active=1 AND f.duty='DESK' AND f.user_id=%d)
            """.formatted(user);
        return receiverScope();
    }

    String receiverScope() {
        requireRole("qf_receiver");
        return """
            r.status IN ('SUBMITTED','ACCEPTED','REJECTED') AND EXISTS (
              SELECT 1 FROM qf_campus_staff f JOIN qf_service_authorization g ON g.campus_id=f.campus_id
              WHERE f.active=1 AND f.duty='RECEIVE' AND f.user_id=%d AND f.campus_id=r.target_campus_id
                AND g.referral_id=r.id AND g.patient_id=r.patient_id AND g.scope='REFERRAL'
                AND g.active=1 AND (g.valid_to IS NULL OR g.valid_to>NOW()))
            """.formatted(SecurityUtils.getUserId());
    }
}
