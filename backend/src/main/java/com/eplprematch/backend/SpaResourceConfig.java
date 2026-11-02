package com.eplprematch.backend;

import java.io.IOException;

import org.springframework.context.annotation.Configuration;
import org.springframework.core.io.Resource;
import org.springframework.web.servlet.config.annotation.ResourceHandlerRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;
import org.springframework.web.servlet.resource.PathResourceResolver;

@Configuration
public class SpaResourceConfig implements WebMvcConfigurer {

	@Override
	public void addResourceHandlers(ResourceHandlerRegistry registry) {
		registry.addResourceHandler("/**")
			.addResourceLocations("classpath:/static/")
			.resourceChain(false)
			.addResolver(new SpaResourceResolver());
	}

	private static class SpaResourceResolver extends PathResourceResolver {

		@Override
		protected Resource getResource(String resourcePath, Resource location) throws IOException {
			Resource resource = super.getResource(resourcePath, location);
			if (resource != null || isExcluded(resourcePath)) {
				return resource;
			}
			return super.getResource("index.html", location);
		}

		private boolean isExcluded(String path) {
			return path.startsWith("api/") || path.equals("api")
					|| path.startsWith("actuator/") || path.equals("actuator")
					|| path.contains(".");
		}

	}

}
