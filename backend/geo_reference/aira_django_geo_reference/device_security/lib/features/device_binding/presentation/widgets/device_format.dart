import '../../domain/device_models.dart';

const _months = [
  'Jan',
  'Feb',
  'Mar',
  'Apr',
  'May',
  'Jun',
  'Jul',
  'Aug',
  'Sep',
  'Oct',
  'Nov',
  'Dec',
];

String formatDeviceDate(DateTime? t) {
  if (t == null) return '—';
  final l = t.toLocal();
  return '${l.day} ${_months[l.month - 1]} ${l.year}';
}

String formatDeviceDateTime(DateTime? t) {
  if (t == null) return '—';
  final l = t.toLocal();
  final hh = l.hour.toString().padLeft(2, '0');
  final mm = l.minute.toString().padLeft(2, '0');
  return '${formatDeviceDate(t)}, $hh:$mm';
}

String deviceTitleOf(DeviceInfoView? d) {
  final t = d?.title ?? '';
  return t.isEmpty ? 'Unknown device' : t;
}
