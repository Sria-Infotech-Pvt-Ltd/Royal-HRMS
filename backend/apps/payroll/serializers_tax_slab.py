"""
Income Tax Slab serializer (new engine) over TaxYearConfig.

The API speaks in slab rows of {from_amount, to_amount, percent, condition}; the table keeps the existing stored shape
{start, end, rate (a fraction), condition} so the code that already reads TaxYearConfig keeps working unchanged.
A charge whose name contains "cess" also keeps `cess_rate` in step for that same code.
"""
from __future__ import annotations

from decimal import Decimal

from rest_framework import serializers

from apps.payroll.models_tax_year import TaxRegime, TaxYearConfig
from apps.payroll.serializers_masters import ChargeSerializer, SlabRowSerializer, plain_number

HUNDRED = Decimal('100')


def slabs_to_api(stored: list) -> list:
    return [{
        'from_amount': plain_number(row.get('start') or 0), 'to_amount': plain_number(row['end']) if row.get('end') is not None else None,
        'percent': plain_number(Decimal(str(row.get('rate', '0'))) * HUNDRED), 'condition': row.get('condition', ''),
    } for row in stored]


def check_slab_rows(rows: list) -> list:
    """Rows in order, no gaps or overlaps, only the last one open-ended. Returns the stored shape."""
    rows = sorted(rows, key=lambda row: row['from_amount'])
    if not rows:
        raise serializers.ValidationError('Add at least one slab row.')
    if rows[0]['from_amount'] != 0:
        raise serializers.ValidationError('The first slab must start at 0.')
    for index, row in enumerate(rows):
        upper = row.get('to_amount')
        is_last = index == len(rows) - 1
        if upper is None and not is_last:
            raise serializers.ValidationError('Only the last slab can be left without an upper limit.')
        if upper is not None and upper <= row['from_amount']:
            raise serializers.ValidationError(f'The slab starting at {row["from_amount"]} must end above its start.')
        if not is_last and rows[index + 1]['from_amount'] != upper:
            raise serializers.ValidationError(f'The slab after {upper} must start exactly at {upper} (no gaps or overlaps).')
    return [{
        'start': str(row['from_amount']), 'end': str(row['to_amount']) if row.get('to_amount') is not None else None,
        'rate': str(row['percent'] / HUNDRED), 'condition': row.get('condition', ''),
    } for row in rows]


class SurchargeRowSerializer(serializers.Serializer):
    """Surcharge band: from this taxable income, this percent of the tax (ascending, no duplicates)."""
    from_amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal('0'))
    percent = serializers.DecimalField(max_digits=6, decimal_places=3, min_value=Decimal('0'), max_value=Decimal('100'))


def surcharge_to_api(stored: list) -> list:
    return [{'from_amount': plain_number(Decimal(str(band['from']))), 'percent': plain_number(Decimal(str(band['rate'])) * HUNDRED)}
            for band in (stored or [])]


def check_surcharge_rows(rows: list) -> list:
    rows = sorted(rows, key=lambda row: row['from_amount'])
    starts = [row['from_amount'] for row in rows]
    if len(set(starts)) != len(starts):
        raise serializers.ValidationError('Two surcharge bands start at the same income.')
    return [{'from': str(row['from_amount']), 'rate': str(row['percent'] / HUNDRED)} for row in rows]


class TaxSlabSerializer(serializers.ModelSerializer):
    regime = serializers.SlugRelatedField(slug_field='code', queryset=TaxRegime.objects.all())
    standard_exemption_amount = serializers.DecimalField(source='standard_deduction', max_digits=12, decimal_places=2, min_value=Decimal('0'))
    rebate_threshold = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, min_value=Decimal('0'))
    slab_rows = SlabRowSerializer(many=True, write_only=True)
    slabs = serializers.SerializerMethodField()
    other_charges = ChargeSerializer(many=True, required=False)
    rebate_max = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True, min_value=Decimal('0'))
    surcharge_rows = SurchargeRowSerializer(many=True, write_only=True, required=False)
    surcharge = serializers.SerializerMethodField()

    class Meta:
        model = TaxYearConfig
        fields = (
            'id', 'name', 'regime', 'financial_year_start', 'effective_from', 'standard_exemption_amount', 'rebate_threshold',
            'allow_tax_exemption', 'other_charges', 'is_active', 'slab_rows', 'slabs', 'created_at', 'updated_at',
            'rebate_max', 'rebate_marginal_relief', 'surcharge_rows', 'surcharge', 'surcharge_marginal_relief',
        )
        read_only_fields = ('id', 'created_at', 'updated_at')
        validators = []         # the unique (regime, year) rule is checked in validate() below so the message is the friendly one, not 'Non field errors'

    def get_slabs(self, obj) -> list:
        return slabs_to_api(obj.slabs)

    def get_surcharge(self, obj) -> list:
        return surcharge_to_api(obj.surcharge_bands)

    def validate_surcharge_rows(self, rows):
        return check_surcharge_rows(rows)

    def validate_slab_rows(self, rows):
        return check_slab_rows(rows)

    def validate(self, attrs):
        regime = attrs.get('regime', getattr(self.instance, 'regime', None))
        year = attrs.get('financial_year_start', getattr(self.instance, 'financial_year_start', None))
        clash = TaxYearConfig.objects.filter(regime=regime, financial_year_start=year)
        if self.instance is not None:
            clash = clash.exclude(pk=self.instance.pk)
        if regime is not None and year and clash.exists():
            raise serializers.ValidationError({'financial_year_start': 'This regime already has a slab for that financial year.'})
        return attrs

    def _apply(self, attrs):
        if 'slab_rows' in attrs:
            attrs['slabs'] = attrs.pop('slab_rows')
        if 'surcharge_rows' in attrs:
            attrs['surcharge_bands'] = attrs.pop('surcharge_rows')
        if 'other_charges' in attrs:
            charges = [{'name': c['name'], 'percent_of_tax': plain_number(c['percent_of_tax'])} for c in attrs['other_charges']]
            attrs['other_charges'] = charges
            cess = next((Decimal(c['percent_of_tax']) for c in charges if 'cess' in c['name'].lower()), Decimal('0'))
            attrs['cess_rate'] = cess / HUNDRED
        attrs.setdefault('rebate_threshold', getattr(self.instance, 'rebate_threshold', Decimal('0')))
        return attrs

    def create(self, validated_data):
        return super().create(self._apply(validated_data))

    def update(self, instance, validated_data):
        return super().update(instance, self._apply(validated_data))
