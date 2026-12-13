package com.sriainfotech.geoattendance.geofence

/** Typed reasons the native worker could not obtain an authorized session. Codes are stable and contain no personal data. */
enum class SessionFailure(val code: String, val definite: Boolean) {
    NO_USER("NO_USER", true),
    UID_MISMATCH("UID_MISMATCH", true),
    PROJECT_MISMATCH("PROJECT_MISMATCH", true),
    ENVIRONMENT_MISMATCH("ENVIRONMENT_MISMATCH", true),
    CONFIG_MISSING("CONFIG_MISSING", true),
    CONFIG_INVALID("CONFIG_INVALID", true),
    AUTH_EXPIRED("AUTH_EXPIRED", true),
    TOKEN_REFRESH_FAILED("TOKEN_REFRESH_FAILED", false),
    ACCOUNT_DISABLED("ACCOUNT_DISABLED", true),
    EMPLOYEE_INACTIVE("EMPLOYEE_INACTIVE", true),
    UNSUPPORTED_ROLE("UNSUPPORTED_ROLE", true),
    PROFILE_MISSING("PROFILE_MISSING", true),
    NETWORK_UNAVAILABLE("NETWORK_UNAVAILABLE", false),
    AUTHORIZATION_UNAVAILABLE("AUTHORIZATION_UNAVAILABLE", false),
    SESSION_INVALIDATED("SESSION_INVALIDATED", false),
    INIT_FAILED("INIT_FAILED", false),

    /** The session token carries a device (`dev`) claim for another phone's key: foreign, never delivered under. */
    DEVICE_MISMATCH("DEVICE_MISMATCH", true),
}
