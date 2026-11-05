package com.eplprematch.backend.common;

import java.util.List;

/**
 * 목록 응답은 배열을 그대로 내보내지 않고 {"items": [...]}로 감싼다.
 */
public record ItemsResponse<T>(List<T> items) {

}
