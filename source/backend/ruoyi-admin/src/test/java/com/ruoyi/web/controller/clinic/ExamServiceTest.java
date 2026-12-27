package com.ruoyi.web.controller.clinic;

import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.*;
import java.util.List;
import java.util.Arrays;

class ExamServiceTest {
    @Test void alwaysLockInStableOrder() {
        assertEquals(List.of(3L,7L,9L),ExamService.ordered(List.of(9L,3L,7L)));
    }

    @Test void cannotOmitOrRepeatSlots() {
        assertThrows(ClinicService.Failure.class,()->ExamService.ordered(List.of(1L,2L)));
        assertThrows(ClinicService.Failure.class,()->ExamService.ordered(List.of(1L,2L,2L)));
        assertThrows(ClinicService.Failure.class,()->ExamService.ordered(Arrays.asList(1L,null,2L)));
    }
}
