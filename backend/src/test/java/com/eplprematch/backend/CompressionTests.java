package com.eplprematch.backend;

import static org.assertj.core.api.Assertions.assertThat;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.util.zip.GZIPInputStream;

import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.SpringBootTest.WebEnvironment;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.jdbc.Sql;

// 응답 gzip 압축 (application.properties server.compression.*). 압축은 Tomcat 커넥터가 하므로 MockMvc가 아니라 실제 포트로 부른다.
// java.net.http.HttpClient는 압축을 풀지 않아 Content-Encoding 헤더와 원래 바이트를 그대로 볼 수 있다
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT, properties = { "DB_USER=unused", "DB_PASSWORD=unused" })
@Import(TestcontainersConfiguration.class)
@Sql(scripts = "/dev-seed.sql", executionPhase = Sql.ExecutionPhase.BEFORE_TEST_CLASS)
class CompressionTests {

	private final HttpClient http = HttpClient.newHttpClient();

	@LocalServerPort
	private int port;

	private HttpResponse<byte[]> get(String path, boolean acceptGzip) throws Exception {
		HttpRequest.Builder request = HttpRequest.newBuilder(URI.create("http://localhost:" + port + path));
		if (acceptGzip) {
			request.header("Accept-Encoding", "gzip");
		}
		return http.send(request.build(), HttpResponse.BodyHandlers.ofByteArray());
	}

	private static String gunzip(byte[] body) throws IOException {
		try (GZIPInputStream in = new GZIPInputStream(new ByteArrayInputStream(body))) {
			return new String(in.readAllBytes(), StandardCharsets.UTF_8);
		}
	}

	@Test
	void largeJsonIsGzippedWhenTheClientAcceptsIt() throws Exception {
		HttpResponse<byte[]> response = get("/api/matches", true);
		assertThat(response.statusCode()).isEqualTo(200);
		assertThat(response.headers().firstValue("Content-Encoding")).hasValue("gzip");
		String json = gunzip(response.body());
		assertThat(json).startsWith("{\"items\":[");
		assertThat(json.length()).isGreaterThan(1024).isGreaterThan(response.body().length);
	}

	@Test
	void withoutAcceptEncodingTheBodyIsPlain() throws Exception {
		HttpResponse<byte[]> response = get("/api/matches", false);
		assertThat(response.statusCode()).isEqualTo(200);
		assertThat(response.headers().firstValue("Content-Encoding")).isEmpty();
		assertThat(new String(response.body(), StandardCharsets.UTF_8)).startsWith("{\"items\":[");
	}

	@Test
	void smallFilesWithAKnownLengthStayPlain() throws Exception {
		// 최소 크기(1KB)는 길이를 아는 응답(정적 파일)에만 걸린다. API JSON은 Spring이 길이 없이(chunked) 보내 Tomcat이
		// 크기와 상관없이 압축한다 (아래 smallJsonIsStillGzipped)
		HttpResponse<byte[]> response = get("/assets/tiny.css", true);
		assertThat(response.statusCode()).isEqualTo(200);
		assertThat(response.body().length).isLessThan(1024);
		assertThat(response.headers().firstValue("Content-Length")).isPresent();
		assertThat(response.headers().firstValue("Content-Encoding")).isEmpty();
	}

	@Test
	void smallJsonIsStillGzipped() throws Exception {
		HttpResponse<byte[]> response = get("/api/teams/999", true);
		assertThat(response.statusCode()).isEqualTo(404);
		assertThat(response.headers().firstValue("Content-Encoding")).hasValue("gzip");
		assertThat(gunzip(response.body())).contains("Team 999 not found");
	}

	@Test
	void staticJavascriptCssAndHtmlAreGzipped() throws Exception {
		// src/test/resources/static/assets/compression-check.* (테스트 전용, 모두 1KB 넘음)
		for (String[] file : new String[][] { { "js", "javascript" }, { "css", "text/css" }, { "html", "text/html" } }) {
			HttpResponse<byte[]> response = get("/assets/compression-check." + file[0], true);
			assertThat(response.statusCode()).as(file[0]).isEqualTo(200);
			assertThat(response.headers().firstValue("Content-Type")).as(file[0])
				.hasValueSatisfying((type) -> assertThat(type).contains(file[1]));
			assertThat(response.headers().firstValue("Content-Encoding")).as(file[0]).hasValue("gzip");
			assertThat(gunzip(response.body())).as(file[0]).contains("CompressionTests");
		}
	}

}
