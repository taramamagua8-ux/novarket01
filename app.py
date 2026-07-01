from flask import Flask, render_template, request, redirect, url_for, session
import sqlite3
import secrets
import os
import smtplib
from datetime import datetime
from decimal import Decimal, InvalidOperation
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from werkzeug.utils import secure_filename
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("NOVARKET_SECRET_KEY") or secrets.token_hex(32)

# ── CONFIGURACIÓN DE BD ───────────────────────────────────────────────────────
# Ya NO hay una conexión global. Cada petición abre y cierra la suya propia.
# Así nunca ocurre el error "Lost connection to MySQL server".
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SQLITE_PATH = os.environ.get('SQLITE_PATH', os.path.join(BASE_DIR, 'instance', 'novarket01.db'))


class SQLiteCursor:
    def __init__(self, cursor, dictionary=False):
        self.cursor = cursor
        self.dictionary = dictionary

    def execute(self, sql, params=()):
        sql = sql.replace('%s', '?').replace('CURDATE()', "DATE('now')").replace('NOW()', 'CURRENT_TIMESTAMP')
        params = tuple(float(value) if isinstance(value, Decimal) else value for value in (params or ()))
        self.cursor.execute(sql, params)
        return self

    def fetchone(self):
        row = self.cursor.fetchone()
        if row is None:
            return None
        return self._convertir(row)

    def fetchall(self):
        rows = self.cursor.fetchall()
        return [self._convertir(row) for row in rows]

    def _convertir(self, row):
        nombres = [columna[0] for columna in self.cursor.description]
        valores = list(row)
        for indice, nombre in enumerate(nombres):
            if nombre.lower() in ('fecha', 'created_at', 'fecha_solicitud') and isinstance(valores[indice], str):
                try:
                    valores[indice] = datetime.fromisoformat(valores[indice])
                except ValueError:
                    pass
        return dict(zip(nombres, valores)) if self.dictionary else tuple(valores)

    @property
    def lastrowid(self):
        return self.cursor.lastrowid

    def close(self):
        self.cursor.close()


class SQLiteConnection:
    def __init__(self):
        os.makedirs(os.path.dirname(SQLITE_PATH), exist_ok=True)
        self.connection = sqlite3.connect(SQLITE_PATH, timeout=30)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute('PRAGMA foreign_keys=ON')

    def cursor(self, dictionary=False, buffered=False):
        return SQLiteCursor(self.connection.cursor(), dictionary=dictionary)

    def commit(self):
        self.connection.commit()

    def rollback(self):
        self.connection.rollback()

    def close(self):
        self.connection.close()


db_config = {
    "host":     os.environ.get("NOVARKET_DB_HOST",     "127.0.0.1"),
    "port":     int(os.environ.get("NOVARKET_DB_PORT", "3306")),
    "user":     os.environ.get("NOVARKET_DB_USER",     "root"),
    "password": os.environ.get("NOVARKET_DB_PASSWORD", ""),
    "database": os.environ.get("NOVARKET_DB_NAME",     "bd_novarket"),
}

def get_db():
    """Abre una conexión fresca a MySQL y la devuelve."""
    return SQLiteConnection()


# ── HELPERS ───────────────────────────────────────────────────────────────────

SCHEMA = '''
CREATE TABLE IF NOT EXISTS clientes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, usuario TEXT NOT NULL, correo TEXT NOT NULL UNIQUE,
    password TEXT NOT NULL, telefono TEXT DEFAULT '', sexo TEXT DEFAULT '', cp TEXT DEFAULT '',
    calle TEXT DEFAULT '', num_ext TEXT DEFAULT '', num_int TEXT DEFAULT '', colonia_barrio TEXT DEFAULT '', foto TEXT
);
CREATE TABLE IF NOT EXISTS vendedores (
    id INTEGER PRIMARY KEY AUTOINCREMENT, usuario TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
    password TEXT NOT NULL, telefono TEXT DEFAULT '', sexo TEXT DEFAULT '', cp TEXT DEFAULT '',
    calle TEXT DEFAULT '', num_ext TEXT DEFAULT '', num_int TEXT DEFAULT '', comprobante TEXT DEFAULT '',
    estado TEXT DEFAULT 'pendiente'
);
CREATE TABLE IF NOT EXISTS local (
    id_local INTEGER PRIMARY KEY AUTOINCREMENT, num_local TEXT NOT NULL UNIQUE, Telefono TEXT,
    tipo_local TEXT, tipo_producto TEXT, nombre_local TEXT, horario TEXT, encargado TEXT,
    vendedor_id INTEGER NOT NULL UNIQUE, foto_perfil TEXT, imagen_principal TEXT,
    imagen1 TEXT, imagen2 TEXT, imagen3 TEXT, imagen4 TEXT, imagen5 TEXT,
    video1 TEXT, video2 TEXT, audio1 TEXT, audio2 TEXT,
    FOREIGN KEY(vendedor_id) REFERENCES vendedores(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS producto (
    id_producto INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT NOT NULL, precio NUMERIC NOT NULL,
    Marca TEXT, Peso TEXT, "Tamaño" TEXT, stock INTEGER DEFAULT 0, tipo_producto TEXT,
    imagen TEXT, id_local INTEGER NOT NULL, vendedor_id INTEGER NOT NULL,
    FOREIGN KEY(id_local) REFERENCES local(id_local) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS promociones (
    id_promociones INTEGER PRIMARY KEY AUTOINCREMENT, Descuento NUMERIC NOT NULL,
    Precio_total NUMERIC NOT NULL, id_producto INTEGER NOT NULL,
    FOREIGN KEY(id_producto) REFERENCES producto(id_producto) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS factura (
    id_factura INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT DEFAULT CURRENT_DATE, total NUMERIC NOT NULL,
    id_cliente INTEGER, id_local INTEGER NOT NULL, estado TEXT DEFAULT 'Pagada'
);
CREATE TABLE IF NOT EXISTS venta (
    id_venta INTEGER PRIMARY KEY AUTOINCREMENT, id_producto INTEGER NOT NULL, cantidad INTEGER NOT NULL,
    precio_unitario NUMERIC NOT NULL, subtotal NUMERIC NOT NULL, id_factura INTEGER NOT NULL,
    fecha TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS compras (
    id_compra INTEGER PRIMARY KEY AUTOINCREMENT, id_cliente INTEGER NOT NULL, id_local INTEGER NOT NULL,
    producto TEXT NOT NULL, cantidad INTEGER NOT NULL, precio_unitario NUMERIC NOT NULL,
    total NUMERIC NOT NULL, fecha TEXT DEFAULT CURRENT_TIMESTAMP, estado TEXT DEFAULT 'Pendiente'
);
CREATE TABLE IF NOT EXISTS opiniones (
    id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT NOT NULL, opinion TEXT NOT NULL,
    recomienda TEXT NOT NULL, imagen TEXT DEFAULT '', fecha TEXT DEFAULT CURRENT_TIMESTAMP
);
'''


def inicializar_bd():
    os.makedirs(os.path.dirname(SQLITE_PATH), exist_ok=True)
    db = sqlite3.connect(SQLITE_PATH)
    db.execute('PRAGMA foreign_keys=ON')
    db.executescript(SCHEMA)
    if not db.execute('SELECT 1 FROM vendedores LIMIT 1').fetchone():
        password = generate_password_hash('demo123')
        db.execute('INSERT INTO clientes (usuario,correo,password,telefono,sexo,cp,calle,num_ext,colonia_barrio) VALUES (?,?,?,?,?,?,?,?,?)',
                   ('Cliente Demo', 'cliente@demo.local', password, '5550000100', 'Otro', '56334', 'Calle Demo', '1', 'Centro'))
        vendedores = [
            ('Vendedor Demo', 'vendedor@demo.local', password, '5550000001', 'Otro', '56334', 'Pasillo A', '1', '', '', 'aprobado'),
            ('Papelería Demo', 'papeleria@demo.local', password, '5550000002', 'Otro', '56334', 'Pasillo B', '2', '', '', 'aprobado'),
            ('Licuados Demo', 'licuados@demo.local', password, '5550000003', 'Otro', '56334', 'Pasillo C', '3', '', '', 'aprobado'),
        ]
        db.executemany('INSERT INTO vendedores (usuario,email,password,telefono,sexo,cp,calle,num_ext,num_int,comprobante,estado) VALUES (?,?,?,?,?,?,?,?,?,?,?)', vendedores)
        locales = [
            ('V001', '5550000001', 'Abarrotes', 'Abarrotes', 'Abarrotes Nova', '08:00 - 19:00', 'Vendedor Demo', 1),
            ('V002', '5550000002', 'Papelería', 'Papelería', 'Papelería Flor', '09:00 - 18:00', 'Papelería Demo', 2),
            ('V003', '5550000003', 'Alimentos', 'Bebidas', 'Licuados Angy', '08:00 - 20:00', 'Licuados Demo', 3),
        ]
        db.executemany('INSERT INTO local (num_local,Telefono,tipo_local,tipo_producto,nombre_local,horario,encargado,vendedor_id) VALUES (?,?,?,?,?,?,?,?)', locales)
        productos = [
            ('Arroz premium', 28, 'Nova', '1 kg', 'Mediano', 30, 'Abarrotes', 'arroz.jpeg', 1, 1),
            ('Frijol negro', 32, 'Campo', '1 kg', 'Mediano', 24, 'Abarrotes', 'frijol.jpeg', 1, 1),
            ('Aceite vegetal', 45, 'Cocina', '1 L', 'Botella', 18, 'Abarrotes', 'aceite.jpeg', 1, 1),
            ('Cuaderno profesional', 38, 'Nova', '100 hojas', 'Profesional', 25, 'Papelería', 'OIP.webp', 2, 2),
            ('Hilos de colores', 22, 'Flor', '5 piezas', 'Paquete', 40, 'Mercería', 'hilos.jpeg', 2, 2),
            ('Botones surtidos', 18, 'Flor', '20 piezas', 'Bolsa', 35, 'Mercería', 'botones.jpeg', 2, 2),
            ('Licuado de fresa', 45, 'Angy', '500 ml', 'Grande', 20, 'Bebidas', 'fresa.jpeg', 3, 3),
            ('Agua de horchata', 30, 'Angy', '1 L', 'Grande', 28, 'Bebidas', 'horchata.jpeg', 3, 3),
            ('Malteada de chocolate', 55, 'Angy', '500 ml', 'Grande', 16, 'Bebidas', 'malteadas.jpeg', 3, 3),
        ]
        db.executemany('INSERT INTO producto (nombre,precio,Marca,Peso,"Tamaño",stock,tipo_producto,imagen,id_local,vendedor_id) VALUES (?,?,?,?,?,?,?,?,?,?)', productos)
        db.executemany('INSERT INTO promociones (Descuento,Precio_total,id_producto) VALUES (?,?,?)', [
            (10, 25.20, 1), (15, 27.20, 2), (20, 30.40, 4), (10, 40.50, 7), (15, 46.75, 9)
        ])
    db.commit()
    db.close()


def password_valido(guardado, enviado):
    try:
        return check_password_hash(guardado, enviado)
    except (ValueError, TypeError):
        return secrets.compare_digest(str(guardado), str(enviado))


inicializar_bd()


def consultar_locales():
    con = get_db()
    cursor = con.cursor(dictionary=True)
    cursor.execute("SELECT * FROM local ORDER BY nombre_local, id_local")
    locales = cursor.fetchall()
    cursor.close()
    con.close()
    return locales


def enviar_correo_aprobacion(destinatario):

    remitente = os.environ.get('NOVARKET_EMAIL')
    password = os.environ.get('NOVARKET_EMAIL_PASSWORD')

    if not remitente or not password:
        print('Correo de aprobación omitido: faltan credenciales SMTP.')
        return False

    try:
        mensaje = MIMEMultipart()
        mensaje["From"] = remitente
        mensaje["To"] = destinatario
        mensaje["Subject"] = "Solicitud aprobada - Novarket"

        cuerpo = """
        <html>
        <body style="font-family:Arial,sans-serif;background:#f4f4f4;padding:20px;">

            <div style="
                max-width:600px;
                margin:auto;
                background:white;
                border-radius:15px;
                overflow:hidden;
                box-shadow:0 4px 10px rgba(0,0,0,0.1);
            ">

                <div style="
                    background:#bd122e;
                    color:white;
                    text-align:center;
                    padding:25px;
                ">
                    <h1>¡Solicitud Aprobada!</h1>
                </div>

                <div style="padding:30px;color:#333;">

                    <h2>Hola 👋</h2>

                    <p>
                        Nos complace informarte que tu solicitud para convertirte
                        en vendedor dentro de <strong>Novarket</strong> ha sido aprobada.
                    </p>

                    <p>
                        Tu cuenta ya se encuentra habilitada para acceder
                        a la plataforma como vendedor.
                    </p>

                    <p>
                        Ahora puedes ingresar a Novarket utilizando el correo
                        y contraseña que registraste durante tu solicitud.
                    </p>

                    <p>
                        Gracias por formar parte de nuestra comunidad.
                    </p>

                    <br>

                    <p>
                        Atentamente,<br>
                        <strong>Equipo Novarket</strong>
                    </p>

                </div>

                <div style="
                    background:#f2f2f2;
                    text-align:center;
                    padding:15px;
                    font-size:12px;
                    color:#666;
                ">
                    © 2026 Novarket - Todos los derechos reservados
                </div>

            </div>

        </body>
        </html>
        """

        mensaje.attach(MIMEText(cuerpo, "html"))

        servidor = smtplib.SMTP("smtp.gmail.com", 587)
        servidor.starttls()

        servidor.login(remitente, password)

        servidor.sendmail(
            remitente,
            destinatario,
            mensaje.as_string()
        )

        servidor.quit()

        print("Correo enviado a:", destinatario)

        return True

    except Exception as e:

        print("ERROR AL ENVIAR CORREO:")
        print(e)

        return False


# ── RUTAS ─────────────────────────────────────────────────────────────────────

@app.route('/')
def bienvenida():
    return render_template('pagina_bienvenida.html')


@app.route('/health')
def health():
    return {'status': 'ok'}, 200


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('acceso'))


@app.route('/acceso')
def acceso():
    return render_template('acceso.html')


@app.route('/seleccionar_cuenta')
def seleccionar_cuenta():
    return render_template('cuenta.html')


@app.route('/pagina')
def inicio():
    return redirect(url_for('bienvenida'))


@app.route('/login', methods=['GET', 'POST'])
def login():
    mensaje = ""

    if request.method == 'POST':
        email    = request.form.get('email')
        password = request.form.get('password')

        if email == os.environ.get('NOVARKET_ADMIN_EMAIL', 'admin@demo.local') and secrets.compare_digest(
            password or '', os.environ.get('NOVARKET_ADMIN_PASSWORD', 'demo123')
        ):
            session.clear()
            session['tipo_usuario'] = 'admin'
            return redirect(url_for('admin_vendedores'))

        con    = get_db()
        cursor = con.cursor(dictionary=True, buffered=True)

        cursor.execute(
            "SELECT * FROM clientes WHERE correo=%s",
            (email,)
        )
        cliente = cursor.fetchone()

        if cliente and password_valido(cliente['password'], password):
            session['tipo_usuario'] = 'cliente'
            session['cliente_id']   = cliente['id']
            cursor.close()
            con.close()
            return redirect(url_for('menu_cliente'))

        cursor.execute(
            "SELECT * FROM vendedores WHERE email=%s AND estado='aprobado'",
            (email,)
        )
        vendedor = cursor.fetchone()
        cursor.close()
        con.close()

        if vendedor and password_valido(vendedor['password'], password):
            session['tipo_usuario'] = 'vendedor'
            session['vendedor_id']  = vendedor['id']
            return redirect(url_for('menu_vendedor'))

        mensaje = "Correo o contraseña incorrectos"

    return render_template('login.html', mensaje=mensaje)


@app.route('/volver_menu')
def volver_menu():

    tipo = session.get('tipo_usuario')

    if tipo == 'cliente':
        return redirect(url_for('menu_cliente'))

    elif tipo == 'vendedor':
        return redirect(url_for('menu_vendedor'))

    return redirect(url_for('pagina_invitado'))


@app.route('/pagina_invitado')
def pagina_invitado():
    return render_template('menuNovarket.html', locales=consultar_locales())


@app.route('/menu_vendedor')
def menu_vendedor():
    if session.get('tipo_usuario') != 'vendedor':
        return redirect(url_for('login'))
    return render_template('menuNovarket2.html', locales=consultar_locales())


@app.route('/productos_vendedor', methods=['GET', 'POST'])
def productos_vendedor():

    vendedor_id = session.get('vendedor_id')

    if session.get('tipo_usuario') != 'vendedor' or not vendedor_id:
        return redirect(url_for('login'))

    con = get_db()
    cursor = con.cursor(dictionary=True)

    cursor.execute(
        "SELECT id_local FROM local WHERE vendedor_id=%s",
        (vendedor_id,)
    )

    local = cursor.fetchone()

    if not local:
        cursor.close()
        con.close()
        return "No tienes un local asociado", 404

    id_local = local['id_local']

    if request.method == 'POST':

        nombre = request.form.get('nombre')
        marca = request.form.get('marca')
        peso = request.form.get('peso')
        tamano = request.form.get('tamano')
        tipo_producto = request.form.get('tipo_producto')

        stock = int(request.form.get('stock') or 0)

        imagen_nombre = None

        imagen = request.files.get('imagen')

        if imagen and imagen.filename:

            carpeta = os.path.join('static', 'productos')
            os.makedirs(carpeta, exist_ok=True)

            imagen_nombre = secure_filename(imagen.filename)

            imagen.save(
                os.path.join(carpeta, imagen_nombre)
            )

        try:
            precio = Decimal(request.form.get('precio') or '')
        except InvalidOperation:
            cursor.close()
            con.close()
            return "Precio inválido", 400

        cursor.execute(
            """
            INSERT INTO producto
            (
                nombre,
                precio,
                Marca,
                Peso,
                Tamaño,
                stock,
                tipo_producto,
                imagen,
                id_local,
                vendedor_id
            )
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            (
                nombre,
                precio,
                marca,
                peso,
                tamano,
                stock,
                tipo_producto,
                imagen_nombre,
                id_local,
                vendedor_id
            )
        )

        con.commit()

        return redirect(url_for('productos_vendedor'))

    cursor.execute(
        """
        SELECT *
        FROM producto
        WHERE id_local=%s
        ORDER BY id_producto DESC
        """,
        (id_local,)
    )

    productos = cursor.fetchall()

    cursor.close()
    con.close()

    return render_template(
        'vendedor_productos.html',
        productos=productos
    )


@app.route('/eliminar_producto/<int:id_producto>', methods=['POST'])
def eliminar_producto(id_producto):
    vendedor_id = session.get('vendedor_id')
    if session.get('tipo_usuario') != 'vendedor' or not vendedor_id:
        return redirect(url_for('login'))

    con    = get_db()
    cursor = con.cursor(dictionary=True)
    cursor.execute("SELECT id_local FROM local WHERE vendedor_id=%s", (vendedor_id,))
    local = cursor.fetchone()

    if not local:
        cursor.close()
        con.close()
        return "No tienes un local asociado", 404

    cursor.execute(
        "DELETE FROM producto WHERE id_producto=%s AND id_local=%s",
        (id_producto, local['id_local']),
    )
    con.commit()
    cursor.close()
    con.close()
    return redirect(url_for('productos_vendedor'))

@app.route('/editar_producto/<int:id_producto>', methods=['GET', 'POST'])
def editar_producto(id_producto):
    vendedor_id = session.get('vendedor_id')

    if session.get('tipo_usuario') != 'vendedor' or not vendedor_id:
        return redirect(url_for('login'))

    con = get_db()
    cursor = con.cursor(dictionary=True)

    cursor.execute("""
        SELECT p.*
        FROM producto p
        JOIN local l ON p.id_local = l.id_local
        WHERE p.id_producto=%s AND l.vendedor_id=%s
    """, (id_producto, vendedor_id))

    producto = cursor.fetchone()

    if not producto:
        cursor.close()
        con.close()
        return "Producto no encontrado", 404

    if request.method == 'POST':

        nombre = request.form.get('nombre')
        marca = request.form.get('marca')
        peso = request.form.get('peso')
        tamano = request.form.get('tamano')
        tipo_producto = request.form.get('tipo_producto')
        stock = request.form.get('stock')

        try:
            precio = Decimal(request.form.get('precio'))
        except:
            precio = producto['precio']

        imagen_nombre = producto['imagen']

        imagen = request.files.get('imagen')

        if imagen and imagen.filename:

            carpeta = os.path.join('static', 'productos')
            os.makedirs(carpeta, exist_ok=True)

            imagen_nombre = secure_filename(imagen.filename)

            imagen.save(
                os.path.join(carpeta, imagen_nombre)
            )

        cursor.execute("""
            UPDATE producto
            SET
                nombre=%s,
                precio=%s,
                Marca=%s,
                Peso=%s,
                Tamaño=%s,
                stock=%s,
                tipo_producto=%s,
                imagen=%s
            WHERE id_producto=%s
        """, (
            nombre,
            precio,
            marca,
            peso,
            tamano,
            stock,
            tipo_producto,
            imagen_nombre,
            id_producto
        ))

        con.commit()

        cursor.close()
        con.close()

        return redirect(url_for('productos_vendedor'))

    cursor.close()
    con.close()

    return render_template(
        'editar_producto.html',
        producto=producto
    )


@app.route('/promociones_vendedor', methods=['GET', 'POST'])
def promociones_vendedor():
    vendedor_id = session.get('vendedor_id')
    if session.get('tipo_usuario') != 'vendedor' or not vendedor_id:
        return redirect(url_for('login'))

    con    = get_db()
    cursor = con.cursor(dictionary=True)

    if request.method == 'POST':
        id_producto = request.form.get('id_producto', type=int)
        try:
            descuento    = Decimal(request.form.get('descuento')    or '')
            precio_total = Decimal(request.form.get('precio_total') or '')
        except InvalidOperation:
            cursor.close()
            con.close()
            return "Datos de promoción inválidos", 400

        if not id_producto or descuento <= 0 or descuento > 100 or precio_total < 0:
            cursor.close()
            con.close()
            return "Datos de promoción inválidos", 400

        cursor.execute(
            """
            SELECT pr.id_producto, pr.precio FROM producto pr
            JOIN local l ON l.id_local = pr.id_local
            WHERE pr.id_producto=%s AND l.vendedor_id=%s
            """,
            (id_producto, vendedor_id),
        )
        producto_promocion = cursor.fetchone()
        if not producto_promocion:
            cursor.close()
            con.close()
            return "Producto no encontrado", 404

        precio_total = round(Decimal(str(producto_promocion['precio'])) * (Decimal('1') - descuento / Decimal('100')), 2)
        cursor.execute(
            "INSERT INTO promociones (Descuento, Precio_total, id_producto) VALUES (%s,%s,%s)",
            (descuento, precio_total, id_producto),
        )
        con.commit()
        cursor.close()
        con.close()
        return redirect(url_for('promociones_vendedor'))

    cursor.execute(
        """
        SELECT pr.* FROM producto pr
        JOIN local l ON l.id_local = pr.id_local
        WHERE l.vendedor_id=%s ORDER BY pr.Marca
        """,
        (vendedor_id,),
    )
    productos = cursor.fetchall()

    cursor.execute(
        """
        SELECT p.id_promociones, p.Descuento, p.Precio_total,
               pr.id_producto, pr.Marca, pr.precio
        FROM promociones p
        JOIN producto pr ON pr.id_producto = p.id_producto
        JOIN local l ON l.id_local = pr.id_local
        WHERE l.vendedor_id=%s
        ORDER BY p.id_promociones DESC
        """,
        (vendedor_id,),
    )
    promociones = cursor.fetchall()
    cursor.close()
    con.close()
    return render_template(
        'promociones_vendedor.html',
        productos=productos,
        promociones=promociones,
    )


@app.route('/eliminar_promocion/<int:id_promocion>', methods=['POST'])
def eliminar_promocion(id_promocion):
    vendedor_id = session.get('vendedor_id')
    if session.get('tipo_usuario') != 'vendedor' or not vendedor_id:
        return redirect(url_for('login'))

    con    = get_db()
    cursor = con.cursor()
    cursor.execute(
        """
        DELETE FROM promociones
        WHERE id_promociones=%s
          AND id_producto IN (
              SELECT pr.id_producto FROM producto pr
              JOIN local l ON l.id_local = pr.id_local
              WHERE l.vendedor_id=%s
          )
        """,
        (id_promocion, vendedor_id),
    )
    con.commit()
    cursor.close()
    con.close()
    return redirect(url_for('promociones_vendedor'))


@app.route('/espera', methods=['GET', 'POST'])
def espera():
    if request.method == 'POST':
        archivo = request.files.get('comprobante')
        if archivo and archivo.filename:
            carpeta = os.path.join('static', 'comprobantes')
            os.makedirs(carpeta, exist_ok=True)
            archivo.save(os.path.join(carpeta, archivo.filename))
            print("Archivo guardado:", archivo.filename)
    return render_template('pagina_espera.html')


@app.route('/menu', methods=['GET', 'POST'])
def menu():
    if request.method == 'POST':
        con    = get_db()
        cursor = con.cursor()
        cursor.execute(
            """
            INSERT INTO clientes
            (usuario, correo, password, telefono, sexo, cp, calle, num_ext, num_int, colonia_barrio)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            (
                request.form.get('usuario'),
                request.form.get('correo'),
                generate_password_hash(request.form.get('password') or ''),
                request.form.get('telefono'),
                request.form.get('sexo'),
                request.form.get('cp'),
                request.form.get('calle'),
                request.form.get('num_ext'),
                request.form.get('num_int'),
                request.form.get('colonia_barrio'),
            )
        )
        cliente_id = cursor.lastrowid
        con.commit()
        cursor.close()
        con.close()

        session['tipo_usuario'] = 'cliente'
        session['cliente_id']   = cliente_id
        return redirect(url_for('menu_cliente'))

    return redirect(url_for('menu_cliente'))


@app.route('/cuenta_usuario')
def cuenta():
    id_cliente = session.get('cliente_id')
    if not id_cliente:
        return redirect(url_for('login'))

    con    = get_db()
    cursor = con.cursor(dictionary=True)
    cursor.execute("SELECT * FROM clientes WHERE id=%s", (id_cliente,))
    cliente = cursor.fetchone()
    cursor.close()
    con.close()

    return render_template('cuenta_usuario.html', cliente=cliente)


@app.route('/actualizar_cliente', methods=['POST'])
def actualizar_cliente():
    id_cliente = session.get('cliente_id')
    if not id_cliente:
        return redirect(url_for('login'))

    con    = get_db()
    cursor = con.cursor()
    cursor.execute(
        """
        UPDATE clientes
        SET usuario=%s, correo=%s, telefono=%s, colonia_barrio=%s
        WHERE id=%s
        """,
        (
            request.form['usuario'],
            request.form['correo'],
            request.form['telefono'],
            request.form.get('colonia_barrio'),
            id_cliente,
        )
    )
    con.commit()
    cursor.close()
    con.close()
    return redirect(url_for('cuenta'))


@app.route('/subir_foto', methods=['POST'])
def subir_foto():
    if 'cliente_id' not in session:
        return redirect(url_for('login'))

    foto = request.files.get('foto')
    if foto and foto.filename:
        carpeta = os.path.join('static', 'fotos_perfil')
        os.makedirs(carpeta, exist_ok=True)
        nombre_archivo = f"cliente_{session['cliente_id']}_{secure_filename(foto.filename)}"
        foto.save(os.path.join(carpeta, nombre_archivo))

        con    = get_db()
        cursor = con.cursor()
        cursor.execute(
            "UPDATE clientes SET foto=%s WHERE id=%s",
            (nombre_archivo, session['cliente_id'])
        )
        con.commit()
        cursor.close()
        con.close()

    return redirect(url_for('cuenta'))


@app.route('/usuario')
def usuario():
    return render_template('usuario_productos.html')


@app.route('/vendedor')
def vendedor():
    return render_template('vendedor_productos.html')


@app.route('/mi_local')
def mi_local():
    vendedor_id = session.get('vendedor_id')
    if session.get('tipo_usuario') != 'vendedor' or not vendedor_id:
        return redirect(url_for('login'))

    con    = get_db()
    cursor = con.cursor(dictionary=True)
    cursor.execute("SELECT * FROM local WHERE vendedor_id=%s", (vendedor_id,))
    local = cursor.fetchone()
    cursor.close()
    con.close()

    return render_template('mi_local.html', local=local)


@app.route('/guardar_local', methods=['POST'])
def guardar_local():
    vendedor_id = session.get('vendedor_id')
    if session.get('tipo_usuario') != 'vendedor' or not vendedor_id:
        return redirect(url_for('login'))

    nombre    = request.form.get('nombre')
    tipo      = request.form.get('tipo')
    horario   = request.form.get('horario')
    encargado = request.form.get('encargado')
    telefono  = request.form.get('telefono')

    def guardar_archivo(campo_form, subcarpeta, prefijo):
        archivo = request.files.get(campo_form)
        if archivo and archivo.filename:
            carpeta = os.path.join('static', subcarpeta)
            os.makedirs(carpeta, exist_ok=True)
            nombre_final = f"{prefijo}_{vendedor_id}_{secure_filename(archivo.filename)}"
            archivo.save(os.path.join(carpeta, nombre_final))
            return nombre_final
        return None

    foto_perfil      = guardar_archivo('foto_perfil',      'fotos_local',    'perfil')
    imagen_principal = guardar_archivo('imagen_principal', 'imagenes_local', 'principal')
    imagen1 = guardar_archivo('imagen1', 'imagenes_local', 'img1')
    imagen2 = guardar_archivo('imagen2', 'imagenes_local', 'img2')
    imagen3 = guardar_archivo('imagen3', 'imagenes_local', 'img3')
    imagen4 = guardar_archivo('imagen4', 'imagenes_local', 'img4')
    imagen5 = guardar_archivo('imagen5', 'imagenes_local', 'img5')
    video1  = guardar_archivo('video1',  'videos_local',   'vid1')
    video2  = guardar_archivo('video2',  'videos_local',   'vid2')
    audio1  = guardar_archivo('audio1',  'audios_local',   'aud1')
    audio2  = guardar_archivo('audio2',  'audios_local',   'aud2')

    # Campos base (siempre se actualizan)
    campos = {
        'nombre_local':  nombre,
        'tipo_local':    tipo,
        'tipo_producto': tipo,
        'horario':       horario,
        'encargado':     encargado,
        'Telefono':      telefono,
    }
    # Archivos: solo se actualizan si se subió algo nuevo
    opcionales = {
        'foto_perfil':      foto_perfil,
        'imagen_principal': imagen_principal,
        'imagen1': imagen1, 'imagen2': imagen2, 'imagen3': imagen3,
        'imagen4': imagen4, 'imagen5': imagen5,
        'video1':  video1,  'video2':  video2,
        'audio1':  audio1,  'audio2':  audio2,
    }
    for k, v in opcionales.items():
        if v:
            campos[k] = v

    columnas  = ', '.join(campos.keys())
    set_clause = ', '.join(f"{k}=excluded.{k}" for k in campos)
    valores   = list(campos.values())

    con    = get_db()
    cursor = con.cursor()
    cursor.execute(
        f"""
        INSERT INTO local (num_local, vendedor_id, {columnas})
        VALUES (%s, %s, {', '.join(['%s'] * len(campos))})
        ON CONFLICT(vendedor_id) DO UPDATE SET {set_clause}
        """,
        [f"V{vendedor_id:03d}", vendedor_id] + valores
    )
    con.commit()
    cursor.close()
    con.close()
    return redirect(url_for('mi_local'))

@app.route('/eliminar_audio_local')
def eliminar_audio_local():

    vendedor_id = session.get('vendedor_id')

    con = get_db()
    cursor = con.cursor(dictionary=True)

    cursor.execute(
        "SELECT audio1 FROM local WHERE vendedor_id=%s",
        (vendedor_id,)
    )

    local = cursor.fetchone()

    if local and local['audio1']:

        ruta = os.path.join(
            'static',
            'audios_local',
            local['audio1']
        )

        if os.path.exists(ruta):
            os.remove(ruta)

        cursor.execute(
            """
            UPDATE local
            SET audio1=NULL
            WHERE vendedor_id=%s
            """,
            (vendedor_id,)
        )

        con.commit()

    cursor.close()
    con.close()

    return redirect(url_for('mi_local'))


@app.route('/local/<int:id_local>')
def detalle_local(id_local):
    con    = get_db()
    cursor = con.cursor(dictionary=True)

    print("CLIENTE ID:", session.get('cliente_id'))
    print("TIPO USUARIO:", session.get('tipo_usuario'))

    con = get_db()
    cursor = con.cursor(dictionary=True)

    cursor.execute("SELECT * FROM local WHERE id_local=%s", (id_local,))
    local = cursor.fetchone()

    if not local:
        cursor.close()
        con.close()
        return "Local no encontrado", 404

    cursor.execute(
        "SELECT * FROM producto WHERE id_local=%s ORDER BY Marca",
        (local['id_local'],),
    )
    productos = cursor.fetchall()

    cliente    = None
    cliente_id = session.get('cliente_id')
    if cliente_id:
        cursor.execute("SELECT * FROM clientes WHERE id=%s", (cliente_id,))
        cliente = cursor.fetchone()
    
    invitado = cliente is None

    cursor.close()
    con.close()
    return render_template(
        'local_usuario.html',
        local=local,
        productos=productos,
        cliente=cliente,
        invitado=invitado
    )


@app.route('/comprar', methods=['POST'])
def comprar():

    cliente_id = session.get('cliente_id')

    if not cliente_id:
        vendedor_id = session.get('vendedor_id')

        if vendedor_id:
            cliente_id = 0
        else:
            return redirect(url_for('login'))

    id_producto = request.form.get('id_producto', type=int)
    cantidad = request.form.get('cantidad', type=int)

    if not id_producto or not cantidad or cantidad < 1:
        return "Datos inválidos", 400

    con = get_db()
    cursor = con.cursor(dictionary=True)

    cursor.execute("""
        SELECT *
        FROM producto
        WHERE id_producto=%s
    """, (id_producto,))

    producto = cursor.fetchone()

    if not producto:
        cursor.close()
        con.close()
        return "Producto no encontrado", 404

    stock_actual = producto['stock']

    if cantidad > stock_actual:
        cursor.close()
        con.close()
        return f"Solo quedan {stock_actual} unidades disponibles"

    subtotal = float(producto['precio']) * cantidad

    # Crear factura
    cursor.execute("""
        INSERT INTO factura
        (
            fecha,
            total,
            id_cliente,
            id_local,
            estado
        )
        VALUES
        (
            CURDATE(),
            %s,
            %s,
            %s,
            'Pagada'
        )
    """,
    (
        subtotal,
        cliente_id,
        producto['id_local']
    ))

    id_factura = cursor.lastrowid

    # Registrar venta
    cursor.execute("""
        INSERT INTO venta
        (
            id_producto,
            cantidad,
            precio_unitario,
            subtotal,
            id_factura,
            fecha
        )
        VALUES
        (
            %s,
            %s,
            %s,
            %s,
            %s,
            NOW()
        )
    """,
    (
        id_producto,
        cantidad,
        producto['precio'],
        subtotal,
        id_factura
    ))

    cursor.execute("""
        INSERT INTO compras
        (
            id_cliente,
            id_local,
            producto,
            cantidad,
            precio_unitario,
            total,
            estado
        )
        VALUES
        (
            %s,
            %s,
            %s,
            %s,
            %s,
            %s,
            'Pendiente'
        )
    """,
    (
        cliente_id,
        producto['id_local'],
        producto['nombre'],
        cantidad,
        producto['precio'],
        subtotal
    ))

    # Descontar stock
    cursor.execute("""
        UPDATE producto
        SET stock = stock - %s
        WHERE id_producto=%s
    """,
    (
        cantidad,
        id_producto
    ))

    con.commit()

    cursor.close()
    con.close()

    return redirect(
        url_for(
            'compra_exitosa',
            factura=id_factura
        )
    )

@app.route('/compra_exitosa')
def compra_exitosa():

    factura = request.args.get('factura')

    return render_template(
        'compra_exitosa.html',
        factura=factura
    )


@app.route('/local-usuario')
def local_usuario():
    locales = consultar_locales()
    if not locales:
        return redirect(url_for('pagina_invitado'))
    return redirect(url_for('detalle_local', id_local=locales[0]['id_local']))


@app.route('/formulario_cliente')
def formulario_cliente():
    return render_template('formulario_cliente.html')


@app.route('/formulario_vendedor', methods=['GET', 'POST'])
def formulario_vendedor():
    if request.method == 'POST':
        archivo        = request.files.get('comprobante')
        nombre_archivo = ""

        if archivo and archivo.filename:
            carpeta = os.path.join('static', 'comprobantes')
            os.makedirs(carpeta, exist_ok=True)
            nombre_archivo = secure_filename(archivo.filename)
            archivo.save(os.path.join(carpeta, nombre_archivo))

        con    = get_db()
        cursor = con.cursor()
        cursor.execute(
            """
            INSERT INTO vendedores
            (usuario, email, password, telefono, sexo, cp, calle, num_ext, num_int, comprobante, estado)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            (
                request.form.get('usuario'),
                request.form.get('email'),
                generate_password_hash(request.form.get('password') or ''),
                request.form.get('telefono'),
                request.form.get('sexo'),
                request.form.get('cp'),
                request.form.get('calle'),
                request.form.get('num_ext'),
                request.form.get('num_int'),
                nombre_archivo,
                'pendiente',
            )
        )
        con.commit()
        cursor.close()
        con.close()
        return redirect(url_for('espera'))

    return render_template('formulario_vendedor.html')


@app.route('/menu_cliente')
def menu_cliente():

    if session.get('tipo_usuario') != 'cliente':
        return redirect(url_for('login'))

    cliente = None

    if 'cliente_id' in session:

        con = get_db()
        cursor = con.cursor(dictionary=True)

        cursor.execute(
            "SELECT * FROM clientes WHERE id=%s",
            (session['cliente_id'],)
        )

        cliente = cursor.fetchone()

        cursor.close()
        con.close()

    return render_template(
        'menuNovarket3.html',
        locales=consultar_locales(),
        cliente=cliente
    )


@app.route('/promociones_usuario')
def promociones_usuario():
    con    = get_db()
    cursor = con.cursor(dictionary=True)
    cursor.execute(
        """
        SELECT p.id_promociones, p.Descuento, p.Precio_total,
               pr.Marca, pr.precio
        FROM promociones p
        JOIN producto pr ON pr.id_producto = p.id_producto
        ORDER BY p.id_promociones DESC
        """
    )
    promociones = cursor.fetchall()
    cursor.close()
    con.close()
    return render_template('promociones_usuario.html', promociones=promociones)


@app.route('/historia')
def historia():
    cliente_id = session.get('cliente_id')
    if not cliente_id:
        return redirect(url_for('login'))

    con    = get_db()
    cursor = con.cursor(dictionary=True)
    cursor.execute(
        """
        SELECT c.id_compra, c.producto, c.cantidad, c.precio_unitario,
               c.total, c.fecha, c.estado, l.nombre_local
        FROM compras c
        LEFT JOIN local l ON l.id_local = c.id_local
        WHERE c.id_cliente=%s
        ORDER BY c.fecha DESC
        """,
        (cliente_id,),
    )
    compras = cursor.fetchall()
    cursor.close()
    con.close()
    return render_template('historia.html', compras=compras)


@app.route('/carrito2')
def carrito2():
    return render_template('carrito2.html')


@app.route('/producto')
def producto():
    return render_template('Productos.html')


@app.route('/formulario')
def formulario():
    return render_template('formulario.html')


@app.route('/admin_vendedores')
def admin_vendedores():
    if session.get('tipo_usuario') != 'admin':
        return redirect(url_for('login'))
    con    = get_db()
    cursor = con.cursor(dictionary=True)
    cursor.execute("SELECT * FROM vendedores WHERE estado='pendiente'")
    vendedores = cursor.fetchall()
    cursor.close()
    con.close()
    return render_template('admin_vendedores.html', vendedores=vendedores)


@app.route('/aprobar_vendedor/<int:id>', methods=['POST'])
def aprobar_vendedor(id):

    if session.get('tipo_usuario') != 'admin':
        return redirect(url_for('login'))

    con = get_db()
    cursor = con.cursor()

    cursor.execute(
        "SELECT email FROM vendedores WHERE id=%s",
        (id,)
    )

    vendedor = cursor.fetchone()

    if not vendedor:
        cursor.close()
        con.close()
        return "Vendedor no encontrado"

    correo = vendedor[0]

    cursor.execute(
        "UPDATE vendedores SET estado='aprobado' WHERE id=%s",
        (id,)
    )

    con.commit()

    cursor.close()
    con.close()

    enviar_correo_aprobacion(correo)

    return redirect(url_for('admin_vendedores'))

@app.route('/historial_ventas')
def historial_ventas():

    vendedor_id = session.get('vendedor_id')

    if not vendedor_id:
        return redirect(url_for('login'))

    con = get_db()
    cursor = con.cursor(dictionary=True)

    cursor.execute("""
        SELECT
            v.id_venta,
            p.nombre AS producto,
            v.cantidad,
            v.subtotal,
            v.fecha
        FROM venta v
        INNER JOIN producto p
            ON p.id_producto = v.id_producto
        WHERE p.vendedor_id = %s
        ORDER BY v.fecha DESC
    """, (vendedor_id,))

    ventas = cursor.fetchall()

    cursor.close()
    con.close()

    return render_template(
        'historial_ventas.html',
        ventas=ventas
    )

@app.route("/opiniones_usuarios")
def opiniones_usuarios():

    con = get_db()
    cursor = con.cursor(dictionary=True)
    cursor.execute('SELECT * FROM opiniones ORDER BY fecha DESC')
    lista = cursor.fetchall()
    cursor.close()
    con.close()

    return render_template(
        "promociones_usuario.html",
        opiniones=lista
    )

@app.route("/guardar_opinion", methods=["POST"])
def guardar_opinion():

    nombre = request.form["nombre"]
    opinion = request.form["opinion"]
    recomienda = request.form["recomienda"]

    imagen = request.files.get("imagen")

    nombre_imagen = ""

    if imagen and imagen.filename != "":
        nombre_imagen = secure_filename(imagen.filename)

        ruta = os.path.join("static", "uploads", nombre_imagen)

        os.makedirs(os.path.dirname(ruta), exist_ok=True)

        imagen.save(ruta)

    con = get_db()
    cursor = con.cursor()
    cursor.execute(
        'INSERT INTO opiniones (nombre,opinion,recomienda,imagen) VALUES (%s,%s,%s,%s)',
        (nombre, opinion, recomienda, nombre_imagen),
    )
    con.commit()
    cursor.close()
    con.close()

    return redirect("/opiniones_usuarios")

# ── ARRANQUE ──────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    debug = os.environ.get("NOVARKET_DEBUG", "0") == "1"
    app.run(host="127.0.0.1", port=5000, debug=debug)
