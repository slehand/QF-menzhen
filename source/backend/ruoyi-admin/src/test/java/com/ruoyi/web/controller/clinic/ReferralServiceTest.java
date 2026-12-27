package com.ruoyi.web.controller.clinic;

import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
import static com.ruoyi.web.controller.clinic.ReferralService.transition;

class ReferralServiceTest {
    @Test void patientMustConfirmBeforeReceiving() {
        assertThrows(ClinicService.Failure.class, () -> transition("WAIT_PATIENT","accept"));
        assertEquals("SUBMITTED",transition("WAIT_PATIENT","confirm"));
        assertEquals("ACCEPTED",transition("SUBMITTED","accept"));
        assertEquals("REJECTED",transition("SUBMITTED","reject"));
    }

    @Test void withdrawalOnlyWhilePending() {
        assertEquals("WITHDRAWN",transition("WAIT_PATIENT","withdraw"));
        assertEquals("WITHDRAWN",transition("SUBMITTED","withdraw"));
    }

    @Test void terminalRecordsCannotBeOverwritten() {
        for (String status : new String[]{"ACCEPTED","REJECTED","WITHDRAWN"})
            for (String action : new String[]{"confirm","accept","reject","withdraw"})
                assertThrows(ClinicService.Failure.class, () -> transition(status,action));
    }
}
