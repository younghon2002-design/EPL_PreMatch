package com.eplprematch.backend;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.health.actuate.endpoint.HealthEndpointGroups;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.context.annotation.Import;
import org.springframework.test.web.servlet.MockMvc;

// 8-b: ALB 대상 그룹이 /actuator/health/readiness로 헬스 체크한다(infra/aws/asg.yaml).
// readiness가 db를 보면 RDS가 잠깐 안 될 때 모든 인스턴스가 비정상 → ASG가 끝없이 교체한다.
// actuator는 ALB로 인터넷에 공개되므로 health 밖의 엔드포인트는 열리지 않아야 한다.
@SpringBootTest(properties = { "DB_USER=unused", "DB_PASSWORD=unused" })
@AutoConfigureMockMvc
@Import(TestcontainersConfiguration.class)
class ActuatorHealthTests {

	@Autowired
	private MockMvc mvc;

	@Autowired
	private HealthEndpointGroups groups;

	@Test
	void readinessAndLivenessAreUp() throws Exception {
		mvc.perform(get("/actuator/health/readiness")).andExpect(status().isOk())
			.andExpect(jsonPath("$.status").value("UP"));
		mvc.perform(get("/actuator/health/liveness")).andExpect(status().isOk())
			.andExpect(jsonPath("$.status").value("UP"));
		// 완성 기준의 /actuator/health는 db까지 본다 (ALB 헬스 경로는 아님)
		mvc.perform(get("/actuator/health")).andExpect(status().isOk())
			.andExpect(jsonPath("$.status").value("UP"));
	}

	@Test
	void probeGroupsDoNotIncludeTheDatabase() {
		assertThat(groups.get("readiness")).isNotNull();
		assertThat(groups.get("liveness")).isNotNull();
		assertThat(groups.get("readiness").isMember("db")).isFalse();
		assertThat(groups.get("liveness").isMember("db")).isFalse();
		assertThat(groups.get("readiness").isMember("readinessState")).isTrue();
		// 전체 health는 db를 포함한다: 위 두 줄이 '그룹에서 뺐기 때문'임을 확인
		assertThat(groups.getPrimary().isMember("db")).isTrue();
	}

	@Test
	void onlyHealthIsExposed() throws Exception {
		for (String path : new String[] { "/actuator/env", "/actuator/flyway", "/actuator/beans", "/actuator/configprops",
				"/actuator/heapdump", "/actuator/info" }) {
			mvc.perform(get(path)).andExpect(status().isNotFound());
		}
	}

}
