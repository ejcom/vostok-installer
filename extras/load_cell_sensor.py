# Показания тензодатчика (ALPS) во фронтах Fluidd/KlipperScreen: вес в граммах как «температура».
#
# Ставит install_alps_display.sh (установщик K3D VOSTOK, MIT) симлинком
# klippy/extras/load_cell_sensor.py. Включающая секция [load_cell_sensor] должна идти в конфиге
# РАНЬШЕ сенсоров: Klipper читает секции по порядку, и [temperature_sensor …] с sensor_type
# load_cell_sensor ищет фабрику в момент загрузки.
#
# Ни Fluidd, ни KlipperScreen не умеют load_cell (в секции датчиков показывают только
# temperature_sensor), поэтому вес отдаётся как temperature объекта [temperature_sensor <имя>]:
# фронты подписывают значение «°C» — этот текст у них зашит («Alps T0 25.3°C» = 25.3 г).
# Источник показаний — ровно один:
#   load_cell: <имя>        — секция [load_cell <имя>] (файл alps_display.cfg установщика);
#   load_cell_probe: True   — зонд [load_cell_probe] (ему нужны counts_per_gram И
#                             reference_tare_counts, иначе показаний нет).
# Пока датчик не откалиброван или не тарирован, отдаётся -273.15 («нет данных», во фронтах -273.2).
# min_temp/max_temp у таких сенсоров игнорируются: граммы — не температура.

import logging

REPORT_TIME = 0.5      # период опроса force_g, с
NO_DATA = -273.15      # «нет данных»: датчик не откалиброван или не тарирован (абсолютный нуль)


class LoadCellSensor:
    def __init__(self, config):
        self.printer = printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        self.name = config.get_name().split()[-1]
        cell = (config.get('load_cell', '') or '').strip()
        probe = config.getboolean('load_cell_probe', False)
        if bool(cell) == probe:
            raise config.error("[temperature_sensor %s]: задайте ровно одну опцию-источник:"
                               " load_cell <имя> или load_cell_probe: True" % (self.name,))
        self.source_name = ('load_cell ' + cell) if cell else 'load_cell_probe'
        self.source = None
        self.mcu = None
        self.callback = None
        self.temp = 0.
        self.sample_timer = self.reactor.register_timer(self._sample_load_cell)
        if printer.get_start_args().get('debugoutput') is not None:
            return                      # отладочный прогон (-o): таймеры и события не нужны
        self.printer.register_event_handler("klippy:connect", self.handle_connect)
        self.printer.register_event_handler("klippy:disconnect", self.handle_disconnect)

    def handle_connect(self):
        # все объекты уже созданы: секция [load_cell …] может стоять в конфиге позже нашей
        self.source = self.printer.lookup_object(self.source_name, None)
        if self.source is None:
            raise self.printer.config_error(
                "[temperature_sensor %s]: в конфигурации нет секции [%s]"
                % (self.name, self.source_name))
        self.mcu = self.printer.lookup_object('mcu')
        self.reactor.update_timer(self.sample_timer, self.reactor.NOW)

    def handle_disconnect(self):
        self.reactor.update_timer(self.sample_timer, self.reactor.NEVER)
        self.source = None
        self.mcu = None

    # интерфейс сенсора heaters/temperature_sensor
    def setup_minmax(self, min_temp, max_temp):
        pass                            # граммы, не температура: температурные пределы не проверяются

    def setup_callback(self, cb):
        self.callback = cb

    def get_report_time_delta(self):
        return REPORT_TIME

    def _sample_load_cell(self, eventtime):
        if self.source is not None:
            try:
                st = self.source.get_status(eventtime) or {}
                force = st.get('force_g')
                if force is None:
                    if st.get('is_calibrated') and st.get('tare_counts') is not None:
                        return eventtime + REPORT_TIME   # калиброван и тарирован, буфер средних
                                                         # ещё пуст (старт): ждём, не портя минимумы
                    force = NO_DATA                      # «нет данных»: не откалиброван/не тарирован
                self.temp = float(force)
                self.callback(self.mcu.estimated_print_time(eventtime), self.temp)
            except Exception:
                logging.exception("load_cell_sensor %s: ошибка чтения показаний" % (self.name,))
        return eventtime + REPORT_TIME

    def get_status(self, eventtime):
        return {'temperature': round(self.temp, 2)}


def load_config(config):
    # Секция [load_cell_sensor]: регистрация sensor_type (раньше сенсоров, см. шапку)
    pheaters = config.get_printer().load_object(config, "heaters")
    pheaters.add_sensor_factory("load_cell_sensor", LoadCellSensor)
