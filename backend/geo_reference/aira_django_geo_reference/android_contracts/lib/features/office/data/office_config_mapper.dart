import '../../../core/firebase/firestore_field_reader.dart';
import '../domain/office_config.dart';

const officeCollection = 'office';

OfficeConfig officeConfigFromMap(Map<String, Object?> map) {
  final r = FieldReader('OfficeConfig', map);
  return OfficeConfig(
    name: r.string('name'),
    latitude: r.number('latitude'),
    longitude: r.number('longitude'),
    radiusMeters: r.number('radiusMeters'),
    timezone: r.string('timezone'),
    configVersion: r.integer('configVersion'),
    isActive: r.boolean('isActive'),
    createdAt: r.timestamp('createdAt'),
    updatedAt: r.timestamp('updatedAt'),
    updatedBy: r.string('updatedBy'),
  );
}

Map<String, Object?> officeConfigToMap(OfficeConfig o) => {
  'name': o.name,
  'latitude': o.latitude,
  'longitude': o.longitude,
  'radiusMeters': o.radiusMeters,
  'timezone': o.timezone,
  'configVersion': o.configVersion,
  'isActive': o.isActive,
  'createdAt': timestampFromDateTime(o.createdAt),
  'updatedAt': timestampFromDateTime(o.updatedAt),
  'updatedBy': o.updatedBy,
};
