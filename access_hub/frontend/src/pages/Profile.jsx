import { useState, useEffect, useCallback } from 'react';
import {
  User,
  Mail,
  Phone,
  Building,
  Calendar,
  Edit,
  Save,
  X,
  Shield,
  ShieldCheck,
  Clock,
  CheckCircle,
  XCircle,
  Eye,
  Settings,
  UserCheck,
  Users,
  BarChart3,
  DoorOpen,
  Activity,
  RotateCw,
  AlertTriangle
} from 'lucide-react';
import { useAuth } from '../contexts/AuthContext';
import { useTheme } from '../contexts/ThemeContext';
import { profileAPI } from '../services/api';

function Profile() {
  const { user } = useAuth();
  const { isDarkMode } = useTheme();
  const [profile, setProfile] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [isEditing, setIsEditing] = useState(false);
  const [retryCount, setRetryCount] = useState(0);
  const [isRetrying, setIsRetrying] = useState(false);
  const [fallbackActive, setFallbackActive] = useState(false);
  const [editForm, setEditForm] = useState({
    username: '',
    email: '',
    phone: '',
    position: ''
  });
  // Permission icons mapping
  const getPermissionIcon = (module) => {
    const iconMap = {
      analytics: BarChart3,
      attendance: Clock,
      departments: Building,
      employees: UserCheck,
      leaves: Calendar,
      organizations: Building,
      roles: Shield,
      settings: Settings,
      shifts: Activity,
      users: Users,
      visitors: DoorOpen
    };
    return iconMap[module] || Eye;
  };

  // Permission color mapping
  const getPermissionColor = (module) => {
    const colorMap = {
      analytics: 'text-iris-600 bg-iris-100',
      attendance: 'text-ink-600 bg-ink-100',
      departments: 'text-green-600 bg-green-100',
      employees: 'text-brand-600 bg-brand-100',
      leaves: 'text-orange-600 bg-orange-100',
      organizations: 'text-brand-600 bg-brand-100',
      roles: 'text-red-600 bg-red-100',
      settings: 'text-ink-600 bg-ink-100',
      shifts: 'text-brand-600 bg-brand-100',
      users: 'text-brand-600 bg-brand-100',
      visitors: 'text-yellow-600 bg-yellow-100'
    };
    return colorMap[module] || 'text-ink-600 bg-ink-100';
  };

  const tryFallbackData = useCallback(async () => {
    if (user) {
      console.log('Using fallback data from AuthContext:', user);
      setProfile(user);
      setFallbackActive(true);
      setEditForm({
        username: user.username || '',
        email: user.email || '',
        phone: user.phone || '',
        position: user.position || ''
      });
      return true;
    }
    return false;
  }, [user]);

  const fetchProfile = useCallback(async (isRetry = false) => {
    try {
      if (isRetry) {
        setIsRetrying(true);
        setRetryCount(prev => prev + 1);
        await new Promise(resolve => setTimeout(resolve, 1000)); // Brief delay for retry
      }
      
      console.log('Fetching profile data...');
      setError(null);
      
      // Use the properly configured profileAPI
      const response = await profileAPI.me();
      console.log('Profile API response:', response);
      
      if (response && response.data && response.data.data && response.data.data.user) {
        const userData = response.data.data.user;
        console.log('User data:', userData);
        setProfile(userData);
        setFallbackActive(false);
        setEditForm({
          username: userData.username || '',
          email: userData.email || '',
          phone: userData.phone || '',
          position: userData.position || ''
        });
      } else {
        console.warn('Invalid response structure:', response);
        setError('Invalid response structure from server');
        await tryFallbackData();
      }
    } catch (error) {
      console.error('Error fetching profile:', error);
      console.error('Error details:', error.response || error.message);
      
      const errorMessage = error.response?.data?.message || error.message || 'Failed to fetch profile data';
      setError(errorMessage);
      
      // Try fallback data on API failure
      await tryFallbackData();
    } finally {
      setLoading(false);
      setIsRetrying(false);
    }
  }, [tryFallbackData]);

  const handleRetry = useCallback(() => {
    setLoading(true);
    setError(null);
    fetchProfile(true);
  }, [fetchProfile]);

  useEffect(() => {
    fetchProfile();
  }, [fetchProfile]);

  // Auto-retry with exponential backoff on failures
  useEffect(() => {
    if (error && !profile && retryCount < 3 && !isRetrying) {
      const retryDelay = Math.pow(2, retryCount) * 2000; // 2s, 4s, 8s
      const timer = setTimeout(() => {
        console.log(`Auto-retry attempt ${retryCount + 1}/3`);
        handleRetry();
      }, retryDelay);

      return () => clearTimeout(timer);
    }
  }, [error, profile, retryCount, isRetrying, handleRetry]);

  const handleEditToggle = () => {
    setIsEditing(!isEditing);
    if (!isEditing) {
      // Reset form when starting to edit
      setEditForm({
        username: profile.username || '',
        email: profile.email || '',
        phone: profile.phone || '',
        position: profile.position || ''
      });
    }
  };

  const handleInputChange = (e) => {
    setEditForm({
      ...editForm,
      [e.target.name]: e.target.value
    });
  };

  const handleSave = async () => {
    try {
      // TODO: only local state changes; save through the API once the backend has a profile update endpoint
      setProfile({ ...profile, ...editForm });
      setIsEditing(false);
      alert('Profile updated successfully!');
    } catch (error) {
      console.error('Error updating profile:', error);
      alert('Error updating profile');
    }
  };

  const formatDate = (dateString) => {
    if (!dateString) return 'N/A';
    try {
      const date = new Date(dateString);
      return date.toLocaleDateString('en-US', {
        month: 'long',
        day: 'numeric', 
        year: 'numeric'
      });
    } catch (error) {
      return 'N/A';
    }
  };

  if (loading) {
    return (
      <div className={`min-h-screen h-[60vh] overflow-y-auto bg-canvas`}>
        <div className="flex justify-center items-center min-h-screen">
          <div className="ah-panel p-10 animate-fade-in">
            <div className="flex flex-col items-center space-y-6">
              {/* Branded Loading Animation */}
              <div className="relative">
                <div className="w-16 h-16 bg-brand-50 rounded-2xl flex items-center justify-center">
                  <div className="w-8 h-8 border-[3px] border-brand-200 border-t-brand-600 rounded-full animate-spin"></div>
                </div>
                {/* Glowing effect */}
                {/* Floating particles */}
                <div className="absolute -top-2 -left-2 w-2 h-2 bg-brand-400 rounded-full" style={{animationDelay: '0s'}}></div>
                <div className="absolute -top-1 -right-3 w-1.5 h-1.5 bg-brand-500 rounded-full" style={{animationDelay: '0.2s'}}></div>
                <div className="absolute -bottom-2 -right-1 w-2 h-2 bg-brand-600 rounded-full" style={{animationDelay: '0.4s'}}></div>
              </div>
              
              <div className="text-center space-y-2 animate-fade-in-delay">
                <h3 className="text-xl font-bold text-ink-900">
                  {isRetrying ? 'Retrying Connection...' : 'Loading Profile'}
                </h3>
                <p className={isDarkMode ? 'text-ink-500' : 'text-ink-600'}>
                  {isRetrying ? `Attempt ${retryCount + 1}/3` : 'Fetching your account information...'}
                </p>
                
                {/* Progress bar */}
                <div className={`w-48 h-1 rounded-full overflow-hidden mt-4 ${isDarkMode ? 'bg-ink-700' : 'bg-ink-200'}`}>
                  <div className="h-full bg-brand-600 rounded-full animate-pulse-slow"></div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (!profile && !loading) {
    return (
      <div className={`min-h-screen h-screen overflow-y-auto bg-canvas`}>
        <div className="max-w-5xl mx-auto px-6 py-12">
          <div className="ah-panel overflow-hidden animate-fade-in">
            {/* Enhanced Error Header */}
            <div className="p-6 border-b border-red-100 bg-red-50/60">
              <div className="flex items-center justify-between">
                <div className="flex items-center space-x-4">
                  <div className="relative">
                    <div className={`w-16 h-16 rounded-2xl flex items-center justify-center transform transition-transform ${isDarkMode ? 'bg-red-900/50' : 'bg-red-100'}`}>
                      <XCircle className={`w-8 h-8 ${isDarkMode ? 'text-red-400' : 'text-red-600'}`} />
                    </div>
                  </div>
                  <div>
                    <h3 className={`text-2xl font-bold ${isDarkMode ? 'text-red-400' : 'text-red-900'}`}>Profile Unavailable</h3>
                    <p className={isDarkMode ? 'text-red-400/70' : 'text-red-700'}>Unable to load profile information</p>
                    {retryCount > 0 && (
                      <p className={`text-sm mt-1 ${isDarkMode ? 'text-red-500' : 'text-red-600'}`}>
                        Failed after {retryCount} attempt{retryCount > 1 ? 's' : ''}
                      </p>
                    )}
                  </div>
                </div>
                
                {/* Connection Status */}
                <div className="text-right">
                  <div className="flex items-center space-x-2 text-sm">
                    <div className="w-2 h-2 bg-red-500 rounded-full animate-pulse"></div>
                    <span className={isDarkMode ? 'text-red-400' : 'text-red-600'}>Connection Error</span>
                  </div>
                </div>
              </div>
            </div>
            
            <div className="p-8 space-y-8">
              {/* Error Details */}
              {error && (
                <div className={`border rounded-xl p-6 ${isDarkMode ? 'bg-red-900/20 border-red-800' : 'bg-red-50 border-red-200'}`}>
                  <div className="flex items-start space-x-3">
                    <div className={`w-8 h-8 rounded-full flex items-center justify-center flex-shrink-0 mt-0.5 ${isDarkMode ? 'bg-red-900/50' : 'bg-red-100'}`}>
                      <XCircle className={`w-4 h-4 ${isDarkMode ? 'text-red-400' : 'text-red-600'}`} />
                    </div>
                    <div>
                      <h4 className={`font-semibold mb-1 ${isDarkMode ? 'text-red-400' : 'text-red-900'}`}>Error Details</h4>
                      <p className={isDarkMode ? 'text-red-400/70' : 'text-red-700'}>{error}</p>
                    </div>
                  </div>
                </div>
              )}
              
              {/* Fallback Data Notice */}
              {user && (
                <div className={`border rounded-xl p-6 ${isDarkMode ? 'bg-ink-900/20 border-ink-800' : 'bg-ink-50 border-ink-200'}`}>
                  <div className="flex items-center justify-between">
                    <div className="flex items-start space-x-3">
                      <div className={`w-8 h-8 rounded-full flex items-center justify-center flex-shrink-0 ${isDarkMode ? 'bg-ink-900/50' : 'bg-ink-100'}`}>
                        <CheckCircle className={`w-4 h-4 ${isDarkMode ? 'text-ink-500' : 'text-ink-600'}`} />
                      </div>
                      <div>
                        <h4 className={`font-semibold mb-1 ${isDarkMode ? 'text-ink-500' : 'text-ink-900'}`}>Fallback Data Available</h4>
                        <p className={`text-sm ${isDarkMode ? 'text-ink-500/70' : 'text-ink-700'}`}>Using cached authentication data as backup</p>
                      </div>
                    </div>
                    
                    <button
                      onClick={() => tryFallbackData()}
                      className={`px-4 py-2 rounded-lg font-medium transition-colors ${isDarkMode ? 'bg-ink-900/50 text-ink-500 hover:bg-ink-900/70' : 'bg-ink-100 text-ink-700 hover:bg-ink-200'}`}
                    >
                      Use Fallback
                    </button>
                  </div>
                </div>
              )}
              
              {/* Recovery Actions */}
              <div className="text-center space-y-6">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <button
                    onClick={handleRetry}
                    disabled={isRetrying}
                    className="group ah-btn ah-btn-primary ah-btn-lg"
                  >
                    <div className="flex items-center justify-center space-x-2">
                      <RotateCw className={`w-5 h-5 ${isRetrying ? 'animate-spin' : 'group-hover:animate-spin'}`} />
                      <span>{isRetrying ? 'Retrying...' : 'Retry Connection'}</span>
                    </div>
                  </button>
                  
                  <button
                    onClick={() => window.location.reload()}
                    className="group ah-btn ah-btn-lg bg-ink-900 text-white hover:bg-ink-800"
                  >
                    <div className="flex items-center justify-center space-x-2">
                      <RotateCw className="w-5 h-5 group-hover:rotate-180 transition-transform duration-300" />
                      <span>Refresh Page</span>
                    </div>
                  </button>
                </div>
                
                {/* Troubleshooting */}
                <div className={`border rounded-xl p-6 text-left ${isDarkMode ? 'bg-ink-900/50 border-ink-700' : 'bg-ink-50 border-ink-200'}`}>
                  <h4 className={`font-semibold mb-3 flex items-center ${isDarkMode ? 'text-white' : 'text-ink-900'}`}>
                    <Settings className="w-4 h-4 mr-2" />
                    Troubleshooting Steps
                  </h4>
                  <ul className={`text-sm space-y-2 ${isDarkMode ? 'text-ink-500' : 'text-ink-600'}`}>
                    <li className="flex items-start space-x-2">
                      <span className="w-1.5 h-1.5 bg-brand-500 rounded-full mt-1.5 flex-shrink-0"></span>
                      <span>Check your internet connection</span>
                    </li>
                    <li className="flex items-start space-x-2">
                      <span className="w-1.5 h-1.5 bg-brand-500 rounded-full mt-1.5 flex-shrink-0"></span>
                      <span>Verify you're logged in with valid credentials</span>
                    </li>
                    <li className="flex items-start space-x-2">
                      <span className="w-1.5 h-1.5 bg-brand-500 rounded-full mt-1.5 flex-shrink-0"></span>
                      <span>Check browser console for technical details</span>
                    </li>
                    <li className="flex items-start space-x-2">
                      <span className="w-1.5 h-1.5 bg-brand-500 rounded-full mt-1.5 flex-shrink-0"></span>
                      <span>Ensure the API server is running and accessible</span>
                    </li>
                  </ul>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className={`min-h-screen overflow-y-auto animate-fade-in bg-canvas`}>
      {/* Fallback Data Warning */}
      {fallbackActive && (
        <div className="px-4 py-3 border-b border-amber-200 bg-amber-50">
          <div className="w-full px-6">
            <div className="flex items-center justify-between">
              <div className="flex items-center space-x-3">
                <div className={`w-6 h-6 rounded-full flex items-center justify-center ${isDarkMode ? 'bg-yellow-900/50' : 'bg-yellow-100'}`}>
                  <AlertTriangle className={`w-4 h-4 ${isDarkMode ? 'text-yellow-400' : 'text-yellow-600'}`} />
                </div>
                <p className={`text-sm font-medium ${isDarkMode ? 'text-yellow-400' : 'text-yellow-800'}`}>
                  Using cached data - Some information may be outdated
                </p>
              </div>
              <button
                onClick={() => {
                  setFallbackActive(false);
                  handleRetry();
                }}
                className={`text-sm font-medium transition-colors ${isDarkMode ? 'text-yellow-400 hover:text-yellow-300' : 'text-yellow-700 hover:text-yellow-900'}`}
              >
                Refresh
              </button>
            </div>
          </div>
        </div>
      )}
      {/* Header */}
      <div className="border-b border-line bg-surface mb-6">
        <div className="w-full px-6 py-8">
          <div className="flex items-center justify-between">
            <div className="flex items-center space-x-6">
              <div className="relative group">
                <div className={`w-20 h-20 flex items-center justify-center text-white text-3xl font-bold bg-ink-900 rounded-2xl`}>
                  {profile.username?.[0]?.toUpperCase() || profile.email?.[0]?.toUpperCase() || 'U'}
                </div>
                {/* Hover effect ring */}
                <div className="absolute inset-0 w-20 h-20 ring-4 ring-brand-400/0 rounded-2xl transition-all duration-300 group-hover:ring-brand-400/30"></div>
              </div>
              <div className="space-y-1">
                <h1 className="font-display text-2xl sm:text-3xl font-bold tracking-tight text-fg">
                  {profile.username || 'User Profile'}
                </h1>
                <p className="text-sm sm:text-base text-fg-muted mt-0.5">{profile.role?.description || 'N/A'}</p>
                <div className="flex items-center mt-2 space-x-4 animate-fade-in-delay">
                  <span className={`px-3 py-1 rounded-full text-sm font-medium status-indicator transform transition-all duration-300 ${
                    profile.is_active 
                      ? `${isDarkMode ? 'bg-green-900/50 text-green-400' : 'bg-green-100 text-green-800'} animate-heartbeat`
                      : `${isDarkMode ? 'bg-red-900/50 text-red-400' : 'bg-red-100 text-red-800'}`
                  }`}>
                    {profile.is_active ? '● Active' : '● Inactive'}
                  </span>
                  <span className={`text-sm capitalize px-3 py-1 rounded-full transition-all duration-300 ${isDarkMode ? 'bg-ink-800 text-ink-500 hover:bg-ink-700' : 'bg-ink-100 text-ink-500 hover:bg-ink-200'}`}>
                    {profile.role?.name?.replace('_', ' ') || 'User'}
                  </span>
                </div>
              </div>
            </div>
            <button
              onClick={handleEditToggle}
              className="group ah-btn ah-btn-secondary ah-btn-md"
            >
              {isEditing ? (
                <div className={`flex items-center space-x-2 ${isDarkMode ? 'text-red-400' : 'text-red-600'}`}>
                  <X className="w-5 h-5 transition-transform duration-300 group-hover:rotate-90" />
                  <span className="font-medium">Cancel</span>
                </div>
              ) : (
                <div className="flex items-center space-x-2 text-brand-600 group-hover:text-brand-700">
                  <Edit className="w-5 h-5 transition-transform duration-300" />
                  <span className="font-medium">Edit Profile</span>
                </div>
              )}
            </button>
          </div>
        </div>
      </div>

      <div className="w-full px-6 space-y-8 mb-40">
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
          
          {/* Personal Information Card */}
          <div className="lg:col-span-1">
            <div className="ah-card overflow-hidden animate-fade-in" style={{animationDelay: '0.1s'}}>
              <div className="ah-card-header">
                <div className="flex items-center space-x-3">
                  <div className={`w-10 h-10 rounded-full flex items-center justify-center scale-on-hover ${isDarkMode ? 'bg-brand-900/50' : 'bg-brand-100'}`}>
                    <User className={`w-5 h-5 ${isDarkMode ? 'text-brand-400' : 'text-brand-600'}`} />
                  </div>
                  <h3 className={`text-xl font-bold ${isDarkMode ? 'text-white' : 'text-ink-900'}`}>Personal Information</h3>
                </div>
              </div>
              <div className="p-6 space-y-6">
                <div className="group">
                  <label className={`block text-sm font-medium mb-2 transition-colors ${isDarkMode ? 'text-ink-500 group-hover:text-brand-400' : 'text-ink-700 group-hover:text-brand-600'}`}>Username</label>
                  {isEditing ? (
                    <input
                      type="text"
                      name="username"
                      value={editForm.username}
                      onChange={handleInputChange}
                      className={`w-full px-4 py-3 border rounded-xl focus:outline-none focus:ring-2 focus:ring-brand-500 focus:border-transparent transition-all duration-300 form-input ${isDarkMode ? 'bg-ink-700 border-ink-600 text-white' : 'border-ink-300'}`}
                    />
                  ) : (
                    <p className={`font-medium px-4 py-3 rounded-xl transition-all duration-300 ${isDarkMode ? 'text-white bg-ink-700/50 hover:bg-ink-700' : 'text-ink-900 bg-ink-50 hover:bg-ink-100'}`}>{profile.username || 'N/A'}</p>
                  )}
                </div>
                <div className="group">
                  <label className={`block text-sm font-medium mb-2 flex items-center transition-colors ${isDarkMode ? 'text-ink-500 group-hover:text-brand-400' : 'text-ink-700 group-hover:text-brand-600'}`}>
                    <Mail className="w-4 h-4 mr-2 icon-spin-hover" />
                    Email Address
                  </label>
                  <p className={`font-medium px-4 py-3 rounded-xl transition-all duration-300 ${isDarkMode ? 'text-white bg-ink-700/50 hover:bg-ink-700' : 'text-ink-900 bg-ink-50 hover:bg-ink-100'}`}>{profile.email || 'N/A'}</p>
                </div>
                <div className="group">
                  <label className={`block text-sm font-medium mb-2 flex items-center transition-colors ${isDarkMode ? 'text-ink-500 group-hover:text-brand-400' : 'text-ink-700 group-hover:text-brand-600'}`}>
                    <Phone className="w-4 h-4 mr-2 icon-spin-hover" />
                    Phone Number
                  </label>
                  {isEditing ? (
                    <input
                      type="text"
                      name="phone"
                      value={editForm.phone}
                      onChange={handleInputChange}
                      className={`w-full px-4 py-3 border rounded-xl focus:outline-none focus:ring-2 focus:ring-brand-500 focus:border-transparent transition-all duration-300 form-input ${isDarkMode ? 'bg-ink-700 border-ink-600 text-white' : 'border-ink-300'}`}
                    />
                  ) : (
                    <p className={`font-medium px-4 py-3 rounded-xl transition-all duration-300 ${isDarkMode ? 'text-white bg-ink-700/50 hover:bg-ink-700' : 'text-ink-900 bg-ink-50 hover:bg-ink-100'}`}>{profile.phone || 'Not provided'}</p>
                  )}
                </div>
              </div>
            </div>
          </div>

          {/* Account Details Card */}
          <div className="lg:col-span-2">
            <div className="ah-card overflow-hidden animate-fade-in" style={{animationDelay: '0.2s'}}>
              <div className="ah-card-header">
                <div className="flex items-center space-x-3">
                  <div className={`w-10 h-10 rounded-full flex items-center justify-center scale-on-hover ${isDarkMode ? 'bg-ink-900/50' : 'bg-ink-100'}`}>
                    <Shield className={`w-5 h-5 ${isDarkMode ? 'text-ink-500' : 'text-ink-600'}`} />
                  </div>
                  <h3 className={`text-xl font-bold ${isDarkMode ? 'text-white' : 'text-ink-900'}`}>Account Details</h3>
                </div>
              </div>
              <div className="p-6">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                  <div className="group">
                    <label className={`block text-sm font-medium mb-2 transition-colors ${isDarkMode ? 'text-ink-500 group-hover:text-ink-500' : 'text-ink-700 group-hover:text-ink-600'}`}>User ID</label>
                    <p className={`font-mono text-sm px-4 py-3 rounded-xl transition-all duration-300 ${isDarkMode ? 'text-white bg-ink-700/50 hover:bg-ink-700' : 'text-ink-900 bg-ink-50 hover:bg-ink-100'}`}>{profile.id}</p>
                  </div>
                  <div className="group">
                    <label className={`block text-sm font-medium mb-2 flex items-center transition-colors ${isDarkMode ? 'text-ink-500 group-hover:text-ink-500' : 'text-ink-700 group-hover:text-ink-600'}`}>
                      <Building className="w-4 h-4 mr-2 icon-spin-hover" />
                      Organization ID
                    </label>
                    <p className={`font-mono text-sm px-4 py-3 rounded-xl transition-all duration-300 ${isDarkMode ? 'text-white bg-ink-700/50 hover:bg-ink-700' : 'text-ink-900 bg-ink-50 hover:bg-ink-100'}`}>{profile.organization_id}</p>
                  </div>
                  <div className="group">
                    <label className={`block text-sm font-medium mb-2 flex items-center transition-colors ${isDarkMode ? 'text-ink-500 group-hover:text-ink-500' : 'text-ink-700 group-hover:text-ink-600'}`}>
                      <Calendar className="w-4 h-4 mr-2 icon-spin-hover" />
                      Account Created
                    </label>
                    <p className={`font-medium px-4 py-3 rounded-xl transition-all duration-300 ${isDarkMode ? 'text-white bg-ink-700/50 hover:bg-ink-700' : 'text-ink-900 bg-ink-50 hover:bg-ink-100'}`}>{formatDate(profile.created_at)}</p>
                  </div>
                  <div className="group">
                    <label className={`block text-sm font-medium mb-2 flex items-center transition-colors ${isDarkMode ? 'text-ink-500 group-hover:text-ink-500' : 'text-ink-700 group-hover:text-ink-600'}`}>
                      <Clock className="w-4 h-4 mr-2 icon-spin-hover" />
                      Last Login
                    </label>
                    <p className={`font-medium px-4 py-3 rounded-xl transition-all duration-300 ${isDarkMode ? 'text-white bg-ink-700/50 hover:bg-ink-700' : 'text-ink-900 bg-ink-50 hover:bg-ink-100'}`}>{formatDate(profile.last_login)}</p>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* Role & Permissions Section */}
        <div className="ah-card overflow-hidden animate-fade-in" style={{animationDelay: '0.3s'}}>
          <div className="ah-card-header">
            <div className="flex items-center justify-between">
              <div className="flex items-center space-x-3">
                <div className={`w-10 h-10 rounded-full flex items-center justify-center scale-on-hover ${isDarkMode ? 'bg-iris-900/50' : 'bg-iris-100'}`}>
                  <ShieldCheck className={`w-5 h-5 ${isDarkMode ? 'text-iris-400' : 'text-iris-600'}`} />
                </div>
                <div>
                  <h3 className={`text-xl font-bold ${isDarkMode ? 'text-white' : 'text-ink-900'}`}>Role & Permissions</h3>
                  <p className={isDarkMode ? 'text-ink-500' : 'text-ink-600'}>Access control and permission details</p>
                </div>
              </div>
              <div className="text-right">
                <p className={`text-sm ${isDarkMode ? 'text-ink-500' : 'text-ink-500'}`}>Role</p>
                <p className={`font-semibold text-lg capitalize ${isDarkMode ? 'text-iris-400' : 'text-iris-600'}`}>{profile.role?.name?.replace('_', ' ')}</p>
              </div>
            </div>
          </div>
          
          <div className="p-6">
            <div className="mb-6">
              <h4 className={`text-lg font-semibold mb-3 ${isDarkMode ? 'text-white' : 'text-ink-800'}`}>Role Description</h4>
              <p className={`p-4 rounded-xl ${isDarkMode ? 'text-ink-300 bg-ink-700/50' : 'text-ink-600 bg-ink-50'}`}>{profile.role?.description}</p>
            </div>

            <div>
              <h4 className={`text-lg font-semibold mb-4 ${isDarkMode ? 'text-white' : 'text-ink-800'}`}>System Permissions</h4>
              {profile.role?.permissions && Object.keys(profile.role.permissions).length > 0 ? (
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
                  {Object.entries(profile.role.permissions).map(([module, actions], index) => {
                    if (module === '*') {
                      return (
                        <div key={module} className="col-span-full">
                          <div className={`border rounded-xl p-4 shadow-sm ${isDarkMode ? 'bg-red-900/20 border-red-800' : 'bg-red-50 border-red-200'}`}>
                            <div className="flex items-center space-x-3">
                              <div className={`w-8 h-8 rounded-full flex items-center justify-center ${isDarkMode ? 'bg-red-900/50' : 'bg-red-100'}`}>
                                <ShieldCheck className={`w-4 h-4 ${isDarkMode ? 'text-red-400' : 'text-red-600'}`} />
                              </div>
                              <div>
                                <h5 className={`font-bold ${isDarkMode ? 'text-red-400' : 'text-red-800'}`}>Super Administrator</h5>
                                <p className={`text-sm ${isDarkMode ? 'text-red-400/70' : 'text-red-600'}`}>Full system access - All modules and operations</p>
                              </div>
                            </div>
                          </div>
                        </div>
                      );
                    }

                    const IconComponent = getPermissionIcon(module);
                    const colorClass = getPermissionColor(module);
                    
                    return (
                      <div key={module} className="group permission-card cursor-pointer" style={{animationDelay: `${index * 0.1}s`}}>
                        <div className={`border rounded-xl p-4 shadow-sm transform transition-all duration-300 hover:shadow-lg ${isDarkMode ? 'bg-ink-700/50 border-ink-600 hover:border-brand-500/50' : 'bg-white border-ink-200'}`}>
                          <div className="flex items-center space-x-3 mb-3">
                            <div className={`w-8 h-8 rounded-full flex items-center justify-center transition-all duration-300 ${colorClass}`}>
                              <IconComponent className="w-4 h-4 transition-transform duration-300 group-hover:rotate-12" />
                            </div>
                            <h5 className={`font-semibold capitalize text-sm transition-colors duration-300 ${isDarkMode ? 'text-ink-300 group-hover:text-brand-400' : 'text-ink-800 group-hover:text-brand-600'}`}>
                              {module.replace('_', ' ')}
                            </h5>
                          </div>
                          <div className="space-y-1">
                            {Array.isArray(actions) ? actions.map((action, actionIndex) => (
                              <span 
                                key={action} 
                                className={`inline-block px-2 py-1 text-xs rounded-md mr-1 mb-1 font-medium transition-all duration-300 ${isDarkMode ? 'bg-ink-600 text-ink-300 hover:bg-brand-900/50 hover:text-brand-400' : 'bg-ink-100 text-ink-700 hover:bg-brand-100 hover:text-brand-700'}`}
                                style={{animationDelay: `${(index * 0.1) + (actionIndex * 0.05)}s`}}
                              >
                                {action}
                              </span>
                            )) : (
                              <span className={`inline-block px-2 py-1 text-xs rounded-md font-medium transition-all duration-300 ${isDarkMode ? 'bg-ink-600 text-ink-300 hover:bg-brand-900/50 hover:text-brand-400' : 'bg-ink-100 text-ink-700 hover:bg-brand-100 hover:text-brand-700'}`}>
                                {actions}
                              </span>
                            )}
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              ) : (
                <div className={`border rounded-xl p-6 text-center ${isDarkMode ? 'bg-ink-700/50 border-ink-600' : 'bg-ink-50 border-ink-200'}`}>
                  <XCircle className={`w-12 h-12 mx-auto mb-3 ${isDarkMode ? 'text-ink-500' : 'text-ink-500'}`} />
                  <p className={isDarkMode ? 'text-ink-500' : 'text-ink-600'}>No specific permissions configured</p>
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Save Changes Button */}
        {isEditing && (
          <div className="flex justify-center animate-fade-in">
            <button
              onClick={handleSave}
              className="group ah-btn ah-btn-primary ah-btn-lg"
            >
              <div className="flex items-center space-x-2">
                <Save className="w-5 h-5 transition-transform duration-300 group-hover:rotate-12" />
                <span>Save Changes</span>
              </div>
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

export default Profile;