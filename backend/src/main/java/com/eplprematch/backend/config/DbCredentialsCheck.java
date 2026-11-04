package com.eplprematch.backend.config;

import java.util.List;

import org.springframework.boot.EnvironmentPostProcessor;
import org.springframework.boot.SpringApplication;
import org.springframework.core.Ordered;
import org.springframework.core.env.ConfigurableEnvironment;
import org.springframework.util.StringUtils;

/**
 * DB_USER·DB_PASSWORD가 없거나 비어 있으면 컨텍스트를 만들기 전에(= DB 연결·Flyway 전에) 기동을 멈춘다.
 * 값은 메시지에 넣지 않고 빠진 키 이름만 알린다.
 */
public class DbCredentialsCheck implements EnvironmentPostProcessor, Ordered {

	static final List<String> REQUIRED = List.of("DB_USER", "DB_PASSWORD");

	@Override
	public void postProcessEnvironment(ConfigurableEnvironment environment, SpringApplication application) {
		List<String> missing = REQUIRED.stream()
			.filter((key) -> !StringUtils.hasText(environment.getProperty(key)))
			.toList();
		if (!missing.isEmpty()) {
			throw new IllegalStateException("Missing required database setting(s): " + String.join(", ", missing)
					+ ". Set them in the repo root .env or as environment variables.");
		}
	}

	// .env를 읽는 ConfigDataEnvironmentPostProcessor 다음에 돌아야 한다
	@Override
	public int getOrder() {
		return Ordered.LOWEST_PRECEDENCE;
	}

}
