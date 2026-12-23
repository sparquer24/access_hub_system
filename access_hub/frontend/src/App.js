// App.js
import { ConfigProvider, theme as antdThemeApi } from 'antd';
import { BrowserRouter as Router } from 'react-router-dom';
import { AuthProvider } from './contexts/AuthContext';
import { ThemeProvider, useTheme } from './contexts/ThemeContext';
import { SubscriptionProvider } from './contexts/SubscriptionContext';
import { ToastProvider } from './contexts/ToastContext';
import RoutesV2 from './routes/RoutesV2';
import Layout from './components/layout/Layout';
import { HelpProvider } from './components/help/HelpContext';
import './App.css';

// Breakpoints at 0.75x so Row/Col/Grid switch at the same physical widths.
// antd derives screen*Min / screen*Max from its own defaults (480, 576, ...),
// not from overridden screen* values, and throws when a Modal or Grid renders
// if they are out of order ("screenXSMin<=screenXS fails"). So all of them are
// set here from the same numbers.
const SCREENS = { XS: 360, SM: 432, MD: 576, LG: 744, XL: 900, XXL: 1200 };
const screenTokens = (() => {
  const names = Object.keys(SCREENS);
  const tokens = {};
  names.forEach((name, i) => {
    tokens[`screen${name}`] = SCREENS[name];
    tokens[`screen${name}Min`] = SCREENS[name];
    const next = names[i + 1];
    if (next) tokens[`screen${name}Max`] = SCREENS[next] - 1;
  });
  return tokens;
})();

// Ant Design speaks the same design tokens as the Tailwind side
// (tailwind.config.js / index.css), so Tables, Modals, Forms and Pickers
// look native to the product rather than default AntD.
const sharedToken = {
  colorPrimary: '#DB2777',
  colorInfo: '#DB2777',
  colorSuccess: '#16A34A',
  colorWarning: '#D97706',
  colorError: '#DC2626',
  colorLink: '#DB2777',
  // Compact density: every size below is 0.75x the previous set, to match the
  // 10.5px root font-size in index.css (the old look at 75% browser zoom).
  borderRadius: 8,
  borderRadiusLG: 10,
  borderRadiusSM: 6,
  controlHeight: 28,
  controlHeightLG: 33,
  controlHeightSM: 18,
  controlHeightXS: 12,
  sizeUnit: 3,            // spacing scale: 3 x (4 +/- n) -> paddings & margins at 0.75x
  fontFamily: 'Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif',
  fontSize: 10.5,
  fontSizeSM: 9,
  fontSizeLG: 12,
  fontSizeXL: 15,
  fontSizeHeading1: 28.5,
  fontSizeHeading2: 22.5,
  fontSizeHeading3: 18,
  fontSizeHeading4: 15,
  fontSizeHeading5: 12,
  lineHeight: 1.5714,     // 16.5px on 10.5px text (was 22px on 14px)
  ...screenTokens,
  motionDurationMid: '0.18s',
  wireframe: false,
};

const lightToken = {
  ...sharedToken,
  colorBgLayout: '#F4F4FF',
  colorBgContainer: '#FFFFFF',
  colorBgElevated: '#FFFFFF',
  colorBorder: '#C3C8F0',
  colorFillSecondary: '#EEF0FF',
  colorBorderSecondary: '#DDE3FF',
  colorText: '#191970',
  colorTextSecondary: '#45458D',
  colorTextTertiary: '#62669F',
  colorTextQuaternary: '#9C9FD6',
  colorFillAlter: '#F4F4FF',
  boxShadow: '0 12px 32px -10px rgba(25, 25, 112, 0.14), 0 4px 8px -4px rgba(25, 25, 112, 0.06)',
  boxShadowSecondary: '0 12px 32px -10px rgba(25, 25, 112, 0.14), 0 4px 8px -4px rgba(25, 25, 112, 0.06)',
};

const darkToken = {
  ...sharedToken,
  colorPrimary: '#EC4899',
  colorInfo: '#EC4899',
  colorLink: '#F472B6',
  colorBgLayout: '#0C0C2A',
  colorBgContainer: '#15153C',
  colorBgElevated: '#1D1D4C',
  colorBorder: '#3E3E7C',
  colorBorderSecondary: '#2C2C62',
  colorText: '#EEF0FF',
  colorTextSecondary: '#B2B4E4',
  colorFillAlter: '#1D1D4C',
};

const components = {
  Button: { fontWeight: 600, primaryShadow: '0 6px 20px -6px rgba(219, 39, 119, 0.45)' },
  Table: { headerSplitColor: 'transparent', cellPaddingBlock: 10 },
  Modal: { borderRadiusLG: 14, titleFontSize: 13.5 },
  Tabs: { titleFontSize: 10.5, inkBarColor: '#DB2777' },
  Card: { borderRadiusLG: 12 },
  Tag: { borderRadiusSM: 999 },
  Menu: { itemBorderRadius: 8 },
};

function AntdThemeBridge({ children }) {
  const { isDarkMode } = useTheme();
  return (
    <ConfigProvider
      theme={{
        algorithm: isDarkMode ? antdThemeApi.darkAlgorithm : antdThemeApi.defaultAlgorithm,
        token: isDarkMode ? darkToken : lightToken,
        components,
      }}
    >
      {children}
    </ConfigProvider>
  );
}

function App() {
  return (
    <Router>
      <AuthProvider>
        <ThemeProvider>
          <AntdThemeBridge>
            <SubscriptionProvider>
              <ToastProvider>
                <HelpProvider>
                  <div className="App">
                    <Layout>
                      <RoutesV2 />
                    </Layout>
                  </div>
                </HelpProvider>
              </ToastProvider>
            </SubscriptionProvider>
          </AntdThemeBridge>
        </ThemeProvider>
      </AuthProvider>
    </Router>
  );
}

export default App;
