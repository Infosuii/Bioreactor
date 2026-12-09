#pragma once

#include <esp_eap_client.h>
#include <esp_idf_version.h>
#include <esp_wifi.h>
#include <mbedtls/asn1.h>
#include <mbedtls/ssl.h>
#include <mbedtls/x509_crt.h>
#include <sdkconfig.h>
#include <string.h>
#include <strings.h>

namespace eduroam {
constexpr char kServerName[] = "eduroam.ucl.ac.uk";
// Recheck the hostname hook and PEAP configuration before updating the SDK.
constexpr bool kReviewedBackend = ESP_IDF_VERSION == ESP_IDF_VERSION_VAL(5, 5, 1);

// Require a literal DNS SAN in addition to the SDK's CA, date and hostname checks.
inline int verifyServer(void*, mbedtls_x509_crt* cert, int depth, uint32_t* flags) {
  if (depth != 0) {
    return 0;
  }
  for (const auto* entry = &cert->subject_alt_names; entry != nullptr; entry = entry->next) {
    const auto& name = entry->buf;
    if (name.tag == (MBEDTLS_ASN1_CONTEXT_SPECIFIC | MBEDTLS_X509_SAN_DNS_NAME) &&
        name.len == sizeof(kServerName) - 1 &&
        strncasecmp(reinterpret_cast<const char*>(name.p), kServerName, name.len) == 0) {
      return 0;
    }
  }
  *flags |= MBEDTLS_X509_BADCERT_CN_MISMATCH;
  return 0;
}

namespace {
mbedtls_ssl_context* verifierProbe = nullptr;
bool probeIntercepted = false;
}

extern "C" int __real_mbedtls_ssl_set_hostname(mbedtls_ssl_context*, const char*);

// ESP-IDF 5.5's EAP backend sets the hostname through this mbedTLS entry point.
extern "C" int __wrap_mbedtls_ssl_set_hostname(mbedtls_ssl_context* ssl, const char* name) {
  const int result = __real_mbedtls_ssl_set_hostname(ssl, name);
  if (result == 0 && name && strcmp(name, kServerName) == 0) {
    mbedtls_ssl_set_verify(ssl, verifyServer, nullptr);
    if (ssl == verifierProbe) {
      probeIntercepted = true;
    }
  }
  return result;
}

inline bool exactVerifierAvailable() {
  mbedtls_ssl_context probe;
  mbedtls_ssl_init(&probe);
  verifierProbe = &probe;
  probeIntercepted = false;
  const int result = mbedtls_ssl_set_hostname(&probe, kServerName);
  verifierProbe = nullptr;
  mbedtls_ssl_free(&probe);
  return result == 0 && probeIntercepted;
}

#if defined(CONFIG_ESP_WIFI_MBEDTLS_TLS_CLIENT) && defined(CONFIG_MBEDTLS_HAVE_TIME_DATE)
constexpr bool kCertificateDatesSupported = true;
#else
constexpr bool kCertificateDatesSupported = false;
#endif

inline bool configure(const char* identity, const char* username, const char* password,
                      const char* ca) {
  bool timeCheckDisabled = true;
  return esp_eap_client_use_default_cert_bundle(false) == ESP_OK &&
         esp_eap_client_set_ca_cert(reinterpret_cast<const unsigned char*>(ca), strlen(ca) + 1) == ESP_OK &&
         esp_eap_client_set_domain_name(kServerName) == ESP_OK &&
         esp_eap_client_set_disable_time_check(false) == ESP_OK &&
         esp_eap_client_get_disable_time_check(&timeCheckDisabled) == ESP_OK &&
         !timeCheckDisabled &&
         esp_eap_client_set_eap_methods(ESP_EAP_TYPE_PEAP) == ESP_OK &&
         esp_eap_client_set_ttls_phase2_method(ESP_EAP_TTLS_PHASE2_MSCHAPV2) == ESP_OK &&
         esp_eap_client_set_identity(reinterpret_cast<const unsigned char*>(identity), strlen(identity)) == ESP_OK &&
         esp_eap_client_set_username(reinterpret_cast<const unsigned char*>(username), strlen(username)) == ESP_OK &&
         esp_eap_client_set_password(reinterpret_cast<const unsigned char*>(password), strlen(password)) == ESP_OK &&
         esp_wifi_sta_enterprise_enable() == ESP_OK;
}
}
