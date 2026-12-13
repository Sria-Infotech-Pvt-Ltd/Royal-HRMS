/// Office-local date for display.
///
/// Only `Asia/Kolkata` (UTC+05:30, no daylight saving) is supported until a
/// timezone database is introduced with daily attendance calculation. Any
/// other zone name falls back to UTC and reports that via [isSupported].
abstract final class OfficeTime {
  static bool isSupported(String timezone) => timezone == 'Asia/Kolkata';

  static Duration _offset(String timezone) => timezone == 'Asia/Kolkata'
      ? const Duration(hours: 5, minutes: 30)
      : Duration.zero;

  /// [nowUtc] shifted to the office's wall-clock (the result's fields are the
  /// local time; its `isUtc` flag is only a container).
  static DateTime local(DateTime nowUtc, String timezone) =>
      nowUtc.toUtc().add(_offset(timezone));

  static const _weekdays = [
    'Monday',
    'Tuesday',
    'Wednesday',
    'Thursday',
    'Friday',
    'Saturday',
    'Sunday',
  ];
  static const _months = [
    'January',
    'February',
    'March',
    'April',
    'May',
    'June',
    'July',
    'August',
    'September',
    'October',
    'November',
    'December',
  ];

  /// e.g. `Sunday, 29 November 2026`.
  static String formatDate(DateTime nowUtc, String timezone) {
    final d = local(nowUtc, timezone);
    return '${_weekdays[d.weekday - 1]}, ${d.day} ${_months[d.month - 1]} ${d.year}';
  }

  /// `YYYY-MM-DD`, the key format used by daily attendance documents.
  static String dateKey(DateTime nowUtc, String timezone) {
    final d = local(nowUtc, timezone);
    String p(int n, [int w = 2]) => n.toString().padLeft(w, '0');
    return '${p(d.year, 4)}-${p(d.month)}-${p(d.day)}';
  }

  /// e.g. `1 December 2026, 14:05` in the office's wall-clock (the zone name is appended for unsupported zones: UTC).
  static String formatDateTime(DateTime utc, String timezone) {
    final d = local(utc, timezone);
    String p(int n) => n.toString().padLeft(2, '0');
    final zone = isSupported(timezone) ? '' : ' UTC';
    return '${d.day} ${_months[d.month - 1]} ${d.year}, ${p(d.hour)}:${p(d.minute)}$zone';
  }

  /// The UTC instants bounding the office-local day [dateKey] (`YYYY-MM-DD`): `[start, end)`.
  /// Fixed-offset zones only (see the class comment), so a day is always exactly 24 hours.
  static ({DateTime start, DateTime end}) dayBoundsUtc(
    String dateKey,
    String timezone,
  ) {
    final d = _parseKey(dateKey);
    final start = DateTime.utc(
      d.year,
      d.month,
      d.day,
    ).subtract(_offset(timezone));
    return (start: start, end: start.add(const Duration(days: 1)));
  }

  /// [dateKey] moved by [days] calendar days (negative = earlier).
  static String shiftDateKey(String dateKey, int days) {
    final d = _parseKey(dateKey);
    final n = DateTime.utc(d.year, d.month, d.day + days);
    String p(int v, [int w = 2]) => v.toString().padLeft(w, '0');
    return '${p(n.year, 4)}-${p(n.month)}-${p(n.day)}';
  }

  /// e.g. `Sunday, 29 November 2026` for a `YYYY-MM-DD` key.
  static String formatDateKey(String dateKey) {
    final d = _parseKey(dateKey);
    final w = DateTime.utc(d.year, d.month, d.day).weekday;
    return '${_weekdays[w - 1]}, ${d.day} ${_months[d.month - 1]} ${d.year}';
  }

  /// `HH:mm` in the office's wall-clock.
  static String formatTime(DateTime utc, String timezone) {
    final d = local(utc, timezone);
    String p(int n) => n.toString().padLeft(2, '0');
    return '${p(d.hour)}:${p(d.minute)}';
  }

  /// `YYYY-MM-DD` keys compare correctly as strings.
  static int compareKeys(String a, String b) => a.compareTo(b);

  static ({int year, int month, int day}) _parseKey(String key) {
    final m = RegExp(r'^(\d{4})-(\d{2})-(\d{2})$').firstMatch(key);
    if (m == null) throw FormatException('not a YYYY-MM-DD date key', key);
    return (
      year: int.parse(m.group(1)!),
      month: int.parse(m.group(2)!),
      day: int.parse(m.group(3)!),
    );
  }
}
