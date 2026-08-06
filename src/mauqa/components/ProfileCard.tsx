import React from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { colors, radius, spacing } from '../theme';
import { Profile } from '../types';

const ROWS: { icon: string; label: string; key: keyof Profile }[] = [
  { icon: '👤', label: 'نام', key: 'name' },
  { icon: '🔧', label: 'کام', key: 'work' },
  { icon: '⭐', label: 'تجربہ', key: 'experience' },
  { icon: '🏙️', label: 'شہر', key: 'city' },
  { icon: '📍', label: 'علاقہ', key: 'area' },
  { icon: '💰', label: 'تنخواہ', key: 'salary' },
];

export default function ProfileCard({ profile }: { profile: Profile }) {
  return (
    <View style={styles.card}>
      {ROWS.map((row) => (
        <View key={row.key} style={styles.row}>
          <Text style={styles.value}>{profile[row.key]}</Text>
          <Text style={styles.label}>
            {row.icon} {row.label}
          </Text>
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    backgroundColor: colors.white,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: colors.line,
    padding: spacing.lg,
    marginBottom: spacing.sm,
  },
  row: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingVertical: spacing.xs,
  },
  label: {
    fontSize: 14,
    color: colors.muted,
  },
  value: {
    fontSize: 15,
    fontWeight: '600',
    color: colors.tealDeep,
    flexShrink: 1,
    textAlign: 'left',
  },
});
