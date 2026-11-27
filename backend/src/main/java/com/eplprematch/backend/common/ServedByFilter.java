package com.eplprematch.backend.common;

import java.io.IOException;
import java.net.InetAddress;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

/**
 * /api 응답에 X-Served-By: 이 서버 이름(호스트 이름)의 SHA-256 앞 8자 (C2). ALB 뒤 서버가 2대 이상일 때 같은 쿠키로 보낸 요청들이
 * 서로 다른 서버에서 처리돼도 이어진다는 것을 보이는 표시다(무상태). 사설 IP가 들어간 호스트 이름을 그대로 내보내지 않으려고 해시로 줄인다.
 */
@Component
public class ServedByFilter extends OncePerRequestFilter {

	public static final String HEADER = "X-Served-By";

	private final String value = shortHash(hostName());

	@Override
	protected boolean shouldNotFilter(HttpServletRequest request) {
		return !request.getRequestURI().startsWith("/api/");
	}

	@Override
	protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
			throws ServletException, IOException {
		response.setHeader(HEADER, value);
		chain.doFilter(request, response);
	}

	static String hostName() {
		try {
			return InetAddress.getLocalHost().getHostName();
		}
		catch (IOException ex) {
			return "unknown";
		}
	}

	static String shortHash(String name) {
		try {
			byte[] digest = MessageDigest.getInstance("SHA-256").digest(name.getBytes(StandardCharsets.UTF_8));
			return HexFormat.of().formatHex(digest, 0, 4);
		}
		catch (NoSuchAlgorithmException ex) {
			throw new IllegalStateException(ex);
		}
	}

}
