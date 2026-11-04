package com.eplprematch.backend.config;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.util.ArrayList;
import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.WebApplicationType;
import org.springframework.boot.context.event.ApplicationFailedEvent;
import org.springframework.context.ApplicationListener;

import com.eplprematch.backend.BackendApplication;

class DbCredentialsCheckTests {

	// 실행 인자는 .env보다 우선하므로 로컬 .env가 있어도 빈 값이 적용된다
	private static final String UNREACHABLE_DB = "--DB_URL=jdbc:postgresql://127.0.0.1:1/never";

	@Test
	void blankDbUserStopsBeforeContextIsCreated() {
		List<ApplicationFailedEvent> failures = new ArrayList<>();
		SpringApplication app = new SpringApplication(BackendApplication.class);
		app.setWebApplicationType(WebApplicationType.NONE);
		app.addListeners((ApplicationListener<ApplicationFailedEvent>) failures::add);

		assertThatThrownBy(() -> app.run("--DB_USER=", "--DB_PASSWORD=secret-value", UNREACHABLE_DB))
			.isInstanceOf(IllegalStateException.class)
			.hasMessageContaining("DB_USER")
			.hasMessageNotContaining("DB_PASSWORD")
			.hasMessageNotContaining("secret-value");
		// 컨텍스트가 만들어지지 않았으므로 DataSource·Flyway도 만들어지지 않았다
		assertThat(failures).singleElement().satisfies((event) -> assertThat(event.getApplicationContext()).isNull());
	}

	@Test
	void blankDbPasswordIsReportedByKeyName() {
		SpringApplication app = new SpringApplication(BackendApplication.class);
		app.setWebApplicationType(WebApplicationType.NONE);

		assertThatThrownBy(() -> app.run("--DB_USER=someone", "--DB_PASSWORD=", UNREACHABLE_DB))
			.isInstanceOf(IllegalStateException.class)
			.hasMessageContaining("DB_PASSWORD")
			.hasMessageNotContaining("someone");
	}

}
