import React, { useState, useEffect, useMemo } from 'react';
import { useLanguage } from '../../context/LanguageContext';
import { useTheme } from '../../context/ThemeContext';
import { useAuth } from '../../context/AuthContext';
import { SystemStorage, type ScanRecord } from '@/services/storage';
import { useScanHistory } from '@/hooks/useScanHistory';
import { syncSavedEvidence } from '@/services/savedEvidence';
import { getProfileApi, updateProfileApi } from '@/services/api';

// Import Baseline Profile Template
import type { UserProfileData } from '@/types/profile';

// Import Subcomponents
import { Breadcrumb } from './components/Breadcrumb';
import { ProfileHeader } from './components/ProfileHeader';
import { ProfileHero } from './components/ProfileHero';
import { PersonalInformation } from './components/PersonalInformation';
import { VerificationActivity } from './components/VerificationActivity';
import { UsageSummary } from './components/UsageSummary';
import { RecentActivity } from './components/RecentActivity';
import { AccountInformation } from './components/AccountInformation';
import { PhotoUploadModal } from './components/PhotoUploadModal';
import { SaveToast } from '@/components/common/SaveToast';

const DAY_MS = 24 * 60 * 60 * 1000;
const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

/** Every scan-based figure on the page, from the user's actual history. */
function deriveFromScans(scans: ScanRecord[], savedCount: number) {
  const now = Date.now();
  const time = (s: ScanRecord) => new Date(s.createdAt).getTime();
  const unable = (s: ScanRecord) =>
    s.result === 'UNABLE_TO_ANALYZE' ||
    s.lifecycleStatus === 'FAILED' ||
    s.lifecycleStatus === 'TIMEOUT';

  const weeklyActivity = Array.from({ length: 7 }, (_, i) => {
    const start = new Date(now - (6 - i) * DAY_MS);
    start.setHours(0, 0, 0, 0);
    const end = start.getTime() + DAY_MS;
    return {
      day: WEEKDAYS[start.getDay()],
      scans: scans.filter((s) => time(s) >= start.getTime() && time(s) < end).length,
    };
  });

  const partial = scans.filter((s) => s.lifecycleStatus === 'PARTIAL').length;
  const unableToAnalyze = scans.filter(unable).length;

  return {
    stats: {
      totalScans: scans.length,
      savedEvidence: savedCount,
      thisWeek: scans.filter((s) => now - time(s) < 7 * DAY_MS).length,
    },
    activity: {
      rumor: scans.filter((s) => s.type === 'RUMOR').length,
      scam: scans.filter((s) => s.type === 'SCAM').length,
      image: scans.filter((s) => s.type === 'IMAGE').length,
    },
    weeklyActivity,
    usage: {
      total: scans.length,
      completed: scans.length - partial - unableToAnalyze,
      partial,
      unableToAnalyze,
    },
    recentActivity: scans.slice(0, 5).map((s) => ({
      id: `act-${s.id}`,
      type: s.type,
      title: s.title,
      time: new Date(s.createdAt).toLocaleDateString(),
      result: (s.result || 'UNVERIFIED') as UserProfileData['recentActivity'][number]['result'],
      scanId: s.id,
    })),
  };
}

export const Profile: React.FC = () => {
  const { lang } = useLanguage();
  const isBn = lang === 'bn';
  const { theme } = useTheme();
  const isLight = theme === 'light';
  const { user: authUser } = useAuth();

  // State Management with dynamic system telemetry
  const [profileData, setProfileData] = useState<UserProfileData>(() => {
    const user = SystemStorage.getUserProfile();

    const activeName = authUser?.full_name || user.name;
    const activeEmail = authUser?.email || user.email;
    const activeRole = authUser?.role ? authUser.role.replace('ROLE_', '') + ' Investigator' : user.role;
    const initials = activeName
      .trim()
      .split(/\s+/)
      .map((p) => p[0])
      .join('')
      .substring(0, 2)
      .toUpperCase();

    return {
      // The scan-based figures are filled in by `view` below.
      ...deriveFromScans([], 0),
      user: {
        id: String(authUser?.id ?? ''),
        timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone,
        language: isBn ? 'বাংলা' : 'English',
        lastActive: '',
        status: '',
        name: activeName,
        email: activeEmail,
        location: user.location,
        phone: user.phone,
        memberSince: user.joinedDate,
        initials,
        accountType: activeRole,
      },
    };
  });
  // Scan-based figures come from the backend history, not from the template.
  const { scans } = useScanHistory(authUser?.id ?? null);
  const [savedCount, setSavedCount] = useState(() => SystemStorage.getSavedEvidence().length);
  useEffect(() => {
    let cancelled = false;
    void syncSavedEvidence().then((snapshot) => {
      if (!cancelled) setSavedCount(snapshot.items.length);
    });
    return () => {
      cancelled = true;
    };
  }, [authUser]);
  const view: UserProfileData = useMemo(
    () => ({ ...profileData, ...deriveFromScans(scans, savedCount) }),
    [profileData, scans, savedCount],
  );
  const [isHeaderEditing, setIsHeaderEditing] = useState(false);
  const [showPhotoModal, setShowPhotoModal] = useState(false);
  const [toastMessage, setToastMessage] = useState<string | null>(null);

  // Sync profile data with Identity microservice and current session
  useEffect(() => {
    let isMounted = true;
    setProfileData((prev) => ({
      ...prev,
      ...(authUser ? {
        user: {
          ...prev.user,
          name: authUser.full_name || prev.user.name,
          email: authUser.email || prev.user.email,
          accountType: authUser.role ? authUser.role.replace('ROLE_', '') + ' Investigator' : prev.user.accountType,
          initials: (authUser.full_name || prev.user.name)
            .trim()
            .split(/\s+/)
            .map((p) => p[0])
            .join('')
            .substring(0, 2)
            .toUpperCase(),
        }
      } : {})
    }));

    getProfileApi().then((remote) => {
      if (!isMounted || !remote) return;
      setProfileData((prev) => ({
        ...prev,
        user: {
          ...prev.user,
          name: remote.full_name || prev.user.name,
          email: remote.email || prev.user.email,
          phone: remote.phone || prev.user.phone,
          location: remote.location || prev.user.location,
          bio: remote.bio || prev.user.bio,
          avatarUrl: remote.avatar_url || prev.user.avatarUrl,
          accountType: remote.role ? remote.role.replace('ROLE_', '') + ' Investigator' : prev.user.accountType,
        }
      }));
    });

    return () => { isMounted = false; };
  }, [authUser]);

  const triggerToast = (msg: string) => {
    setToastMessage(msg);
    setTimeout(() => setToastMessage(null), 3000);
  };

  const handleUpdateUser = async (updatedFields: Partial<UserProfileData['user']>) => {
    SystemStorage.updateUserProfile({
      name: updatedFields.name,
      email: updatedFields.email,
      phone: updatedFields.phone,
      location: updatedFields.location,
    });

    setProfileData((prev) => ({
      ...prev,
      user: {
        ...prev.user,
        ...updatedFields
      }
    }));

    try {
      // Resolves to null when the server rejects the change (e.g. a name
      // shorter than 2 characters).
      const saved = await updateProfileApi({
        full_name: updatedFields.name,
        phone: updatedFields.phone,
        location: updatedFields.location,
        bio: updatedFields.bio,
      });
      if (!saved) {
        triggerToast(
          isBn
            ? 'সার্ভারে সংরক্ষণ করা যায়নি (নাম কমপক্ষে ২ অক্ষরের হতে হবে)। শুধু এই ডিভাইসে রাখা হয়েছে।'
            : 'Could not save to the server (name must be at least 2 characters). Kept on this device only.',
        );
        return;
      }
    } catch (e) {
      console.warn('[Profile] Remote sync failed, saved locally:', e);
    }

    triggerToast(isBn ? 'প্রোফাইল তথ্য সফলভাবে সংরক্ষিত হয়েছে' : 'Profile updated successfully');
  };

  const handleAvatarSuccess = (msg: string, avatarUrl?: string) => {
    if (avatarUrl) {
      setProfileData((prev) => ({
        ...prev,
        user: {
          ...prev.user,
          avatarUrl,
        }
      }));
    }
    triggerToast(msg);
  };

  return (
    <div className={`min-h-screen relative pb-28 ${isLight ? 'bg-[#F7F9FC]' : 'bg-slate-950 text-white'}`}>
      {/* Background Quiet Glows (Section 29) */}
      <div className="absolute top-0 right-10 w-[450px] h-[450px] bg-blue-500/5 dark:bg-blue-600/5 rounded-full blur-[120px] pointer-events-none" />
      <div className="absolute bottom-10 left-10 w-[400px] h-[400px] bg-indigo-500/5 dark:bg-indigo-600/5 rounded-full blur-[100px] pointer-events-none" />

      <div className="max-w-[1240px] mx-auto px-4 md:px-6 py-4 md:py-6 space-y-8 relative z-10">

        {/* 1. Breadcrumb (0ms) */}
        <Breadcrumb isBn={isBn} />

        {/* 2. Page Header (100ms) */}
        <ProfileHeader
          isEditing={isHeaderEditing}
          onToggleEdit={() => setIsHeaderEditing(!isHeaderEditing)}
          isBn={isBn}
        />

        {/* 3. Profile Hero Card (200ms) */}
        <ProfileHero
          user={view.user}
          stats={view.stats}
          onOpenUploadPhoto={() => setShowPhotoModal(true)}
          isBn={isBn}
        />


        {/* Desktop 2-Column Section Layout (Section 30) */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start">
          {/* Left Column */}
          <div className="space-y-6">
            {/* Personal Information Card (350ms) */}
            <PersonalInformation
              user={view.user}
              onUpdateUser={handleUpdateUser}
              onTriggerToast={triggerToast}
              isBn={isBn}
            />

            {/* Recent Activity Card (650ms) */}
            <RecentActivity
              items={view.recentActivity}
              isBn={isBn}
            />
          </div>

          {/* Right Column */}
          <div className="space-y-6">
            {/* Verification Activity Card & Chart (500ms) */}
            <VerificationActivity
              activity={view.activity}
              weeklyActivity={view.weeklyActivity}
              isBn={isBn}
            />

            {/* Usage Summary Card (650ms) */}
            <UsageSummary
              usage={view.usage}
              savedCount={view.stats.savedEvidence}
              isBn={isBn}
            />

            {/* Account Information Card */}
            <AccountInformation
              user={view.user}
              onTriggerToast={triggerToast}
              isBn={isBn}
            />
          </div>
        </div>

        {/* Modals & Toasts */}
        <PhotoUploadModal
          isOpen={showPhotoModal}
          onClose={() => setShowPhotoModal(false)}
          onUploadSuccess={handleAvatarSuccess}
          isBn={isBn}
        />

        <SaveToast message={toastMessage} />
      </div>
    </div>
  );
};

export default Profile;
